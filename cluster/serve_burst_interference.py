"""Replay a registered condition from one open-loop client against one or two L40S replicas."""
import argparse
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

from burst_interference import frozen, require
from controller_study import read, write


def assign_replicas(events, count):
    result = {e['id']:i % count for i,e in enumerate(events)}
    require(count in (1,2) and len(result)==len(events), 'Invalid replica assignment')
    return result


def run_requests(trace, urls, questions, tokenizer, calibration, arm, spec, out):
    from load_policy import Mixture, QuotaCell, read_signal
    from matched_real_answers import make_runner, policy_runner, server_process_start
    from matched_serving import run_cell, wait_idle
    from profiling_pass import Sampler
    from sustained_calibration import write_rows
    routes = assign_replicas(trace['events'],len(urls))
    action = '1:0+cap@1536' if arm=='mixed1536' else '1:0'
    policy = Mixture(dict(name=arm,shares={action:1.}))
    quota = None
    if arm in ('queue-delay','blind-delay'):
        ids = [e['question_id'] for e in trace['events'] if e['stream']=='target' and e['measured']]
        rule = SimpleNamespace(name='math-hold',mode='queue' if arm=='queue-delay' else 'blind',
                  count=round(len(ids)*spec['hold_fraction']),max_age_s=spec['max_signal_age_s'],limited=True,standard=False)
        quota = QuotaCell(rule,ids,trace['seed'])
    for url in urls:
        wait_idle(url)
    epochs = [server_process_start(url) for url in urls]
    monitors = [Sampler(url,1,gpu=False) for url in urls]
    runners = [policy_runner(make_runner(trace,questions,tokenizer,url,'m'),policy,monitor,trace['seed'])
               for url,monitor in zip(urls,monitors,strict=True)]

    def dispatch(event,n,budget,remaining):
        entered = time.monotonic()
        i = routes[event['id']]
        hold, reason, signal, sequence = 0., None, None, None
        if quota and event['stream']=='target':
            signal = read_signal(monitors[i].server,entered-monitors[i].t0)
            limited,reason = quota.choose(signal,trace['seed'],event['question_id'])
            sequence = quota.decision_index(event['question_id'])
            if limited:
                hold = spec['hold_s']
                time.sleep(min(hold,remaining))
        send = time.monotonic()
        left = remaining - (send-entered)
        result = runners[i](event,n,budget,left) if left>0 else dict(status='timeout',error='Offer expired before send')
        return dict(result,worker_enter_monotonic_s=entered,send_monotonic_s=send,replica=i,
                    requested_hold_s=hold,hold_reason=reason,hold_signal=signal,hold_index=sequence)

    with ExitStack() as sampling:
        for m in monitors:
            m.start()
            sampling.callback(m.stop)
        begin = time.monotonic()
        jobs = run_cell(trace,urls[0],'m',1,0,calibration['reference_budget'],timeout_s=120,drain_s=120,
                        max_inflight=512,job_runner=dispatch,admission_offsets=[e['at_s'] for e in trace['events']])
        end = time.monotonic()
    for row in jobs:
        if 'send_monotonic_s' in row:
            row['worker_dispatched_at_s'] = row['dispatched_at_s']
            row['dispatched_at_s'] += row['send_monotonic_s'] - row['worker_enter_monotonic_s']
            row['dispatch_lag_s'] = row['dispatched_at_s'] - row['at_s']
    write_rows(out/'jobs.jsonl',jobs)
    for i,m in enumerate(monitors):
        write_rows(out/f'server-{i}.jsonl',m.server)
    require(epochs==[server_process_start(url) for url in urls], 'A server restarted during measurement')
    write(out/'clocks.json',dict(client_begin_monotonic_s=begin,client_end_monotonic_s=end,
                sampler_start_monotonic_s=[m.t0 for m in monitors],server_epochs=epochs,wall_s=end-begin))


def device_processes(marker):
    cmd = ['nvidia-smi','--query-compute-apps=pid,gpu_uuid','--format=csv,noheader,nounits']
    try:
        rows = subprocess.run(cmd,text=True,capture_output=True,timeout=12,check=False)
    except (OSError,subprocess.TimeoutExpired):
        return []
    selected = []
    for line in rows.stdout.splitlines():
        pid,sep,uuid = line.partition(',')
        if sep and pid.strip().isdigit():
            try:
                env = (Path('/proc')/pid.strip()/'environ').read_bytes().split(b'\0')
            except (FileNotFoundError,PermissionError,ProcessLookupError):
                continue
            if ('HPML_BURST_WORKER='+marker).encode() in env:
                selected.append(uuid.strip())
    return sorted(set(selected))


def run(study, name):
    root, spec = frozen(study)
    group = spec['groups'][name]
    assets = Path(study['assets'])
    os.environ.update(HF_HOME=str(assets/'hf-cache'),HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',
             TOKENIZERS_PARALLELISM='false',VLLM_NO_USAGE_STATS='1',DO_NOT_TRACK='1',VLLM_USE_FLASHINFER_SAMPLER='0')
    os.environ['PATH'] = str(assets/'gpu-env/bin')+os.pathsep+os.environ['PATH']
    import torch
    import vllm
    from matched_real_answers import load_tokenizer
    from pressure_followup import server
    from run_dynamic_load import gpu_hardware
    job = os.environ['SLURM_JOB_ID']
    total = torch.cuda.device_count()
    require(total==group['gpus'], 'Wrong number of allocated GPUs')
    visible = os.environ.get('CUDA_VISIBLE_DEVICES',','.join(str(i) for i in range(total))).split(',')
    require(len(visible)==total, 'Inconsistent visible GPU list')
    devices = [dict(gpu_hardware(torch.cuda.get_device_properties(i)),vllm=vllm.__version__,visible=visible[i])
               for i in range(total)]
    require(all('L40S' in d['gpu'] for d in devices) and len({d['uuid'] for d in devices})==total, 'Wrong GPU model or duplicate device')
    window = root/'inputs'/group['window']
    cfg,questions,cal = (read(window/file) for file in ('protocol.json','questions.json','calibration.json'))
    for d in devices:
        d.update(kv_cache_tokens_requested=cfg['cache_tokens'],kv_cache_memory_bytes=cfg['cache_bytes'])
    allocation = root/'runs'/name
    allocation.mkdir(parents=True,exist_ok=True)
    with (allocation/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        attempt = allocation/('job-'+job)
        attempt.mkdir()
        write(attempt/'hardware.json',devices)
        tokenizer = load_tokenizer()
        for pos,arm in enumerate(group['arms'],1):
            trace = read(window/('background.json' if arm=='background' else 'mixed.json'))
            out = attempt/f'{pos}-{arm}'
            out.mkdir()
            with ExitStack() as servers:
                urls = []
                for i in range(2 if arm=='replicas2' else 1):
                    marker = f'{job}-{name}-{pos}-{i}'
                    write(out/f'start-{i}.json',dict(uuid=devices[i]['uuid'],visible=visible[i],marker=marker,job=job))
                    with patch.dict(os.environ,CUDA_VISIBLE_DEVICES=visible[i],HPML_BURST_WORKER=marker):
                        url = servers.enter_context(server(cfg['server_command'],2,out/f'worker-{i}'))
                    urls.append(url)
                    observed = device_processes(marker)
                    require(not observed or observed==[devices[i]['uuid']], 'Engine running on unexpected GPU')
                    write(out/f'worker-{i}'/'binding.json',dict(uuid=devices[i]['uuid'],visible=visible[i],
                          observed_engine_uuids=observed,url=url,marker=marker))
                run_requests(trace,urls,questions,tokenizer,cal,arm,spec,out)
            write(out/'done.json',dict(arm=arm,position=pos,job=job,replicas=len(urls),input_sha256=spec['inputs_sha256']))
            print(f'Completed {name} {arm} on {len(urls)} replica(s)',flush=True)
        write(attempt/'complete.json',dict(group=name,job=job,arms=group['arms'],gpus=total))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('group')
    args=parser.parse_args()
    run(read(args.study),args.group)
