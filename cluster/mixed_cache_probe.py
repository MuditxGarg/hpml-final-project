"""Run a time-bounded real-answer check if both background cache pairs favor doubling."""
import argparse
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import hashlib
import os
import signal
import subprocess
import sys
import time

from analyze_queue_outcomes import power_integral
from controller_report import phase_background
from controller_study import read, sha, slurm_seconds, verify_bundle, write
from pressure_followup import server
from report_cap_ablation import json_rows
from report_pressure_followup import cache_results
from run_dynamic_load import gpu_hardware


def trigger(follow):
    inputs, attempt = follow/'inputs', follow/'attempt-1'
    p = read(inputs/'protocol.json')
    done = read(attempt/'execution.json').get('cache_pairs', [])
    first = p['cache_seeds'][:2]
    if done[:2] != first:
        return False, []
    limit = read(inputs/'calibration.json')['latency_targets_s'][-1]
    _, _, differences = cache_results(attempt, inputs, {'cache_pairs':first}, p, limit)
    passed = all(r['timely_fraction_gap'] > 0 and r['mean_pressure_p95_gap_s'] is not None and r['mean_pressure_p95_gap_s'] < 0
                 for r in differences)
    return passed, differences


def measure(url, trace, questions, tokenizer, policy, calibration, directory, admission_offsets=None,
            host_log=None):
    from matched_real_answers import make_runner, policy_runner, server_process_start
    from matched_serving import run_cell, wait_idle
    from profiling_pass import Sampler
    from sustained_calibration import write_rows
    directory.mkdir()
    wait_idle(url)
    epoch = server_process_start(url)
    monitor = Sampler(url, 1, gpu=True)
    with ExitStack() as cleanup:
        monitor.start()
        cleanup.callback(monitor.stop)
        if host_log is not None:
            from serving_host_timing import sample_host
            cleanup.enter_context(sample_host(host_log, directory, monitor.t0))
        if hasattr(policy, 'for_cell'):
            targets = [e['question_id'] for e in trace['events'] if e['stream']=='target' and e['measured']]
            policy = policy.for_cell(targets, trace['seed'])
        runner = policy_runner(make_runner(trace, questions, tokenizer, url, 'm'), policy, monitor, trace['seed'])
        admission = {} if admission_offsets is None else {'admission_offsets': admission_offsets}
        jobs = run_cell(trace, url, 'm', 1, 0, calibration['reference_budget'], timeout_s=120, drain_s=120,
                        max_inflight=512, job_runner=runner, **admission)
    if server_process_start(url) != epoch:
        raise ValueError('Server restarted during the mixed cache measurement')
    write_rows(directory/'jobs.jsonl', jobs)
    write_rows(directory/'server.jsonl', monitor.server)
    write_rows(directory/'gpu.jsonl', monitor.device)


def analyze(directory, trace, gold, limit, output_budget=1536):
    import answer_scoring
    from matched_real_answers import recorded_action
    from sustained_calibration import TOKENS
    allowed_actions = {'1:0': 2048, '1:0+cap@1536': 1536} if output_budget is None else {
        ('1:0' if output_budget == 2048 else f'1:0+cap@{output_budget}'): output_budget}
    jobs = json_rows(directory/'jobs.jsonl')
    if len(jobs) != len(trace['events']) or any(any(r.get(k)!=v for k,v in e.items()) for r,e in zip(jobs,trace['events'])):
        raise ValueError('Target identity, background payload or arrival schedule changed')
    targets = [r for r in jobs if r['stream']=='target' and r['measured']]
    grades = []
    for row in targets:
        q = row['question_id']
        stages = [s for part in row.get('parts',[]) for s in part['stages']]
        if stages:
            expected = int(hashlib.sha256(f'{trace["seed"]}:{q}:0'.encode()).hexdigest()[:8],16) % (2**31)
            action = recorded_action(row)
            if len(stages)!=1 or action not in allowed_actions or stages[0]['request']['seed']!=expected or stages[0]['request']['max_tokens']!=allowed_actions[action]:
                raise ValueError('Target generation seed or action changed')
        if row['status'] in ('completed','no_answer'):
            text = stages[0]['response']['choices'][0]['text']
            if answer_scoring.norm_key(answer_scoring.last_boxed(text)) != answer_scoring.norm_key(row.get('pred')):
                raise ValueError('Target answer extraction mismatch')
        correct = bool(row['status']=='completed' and row.get('pred') is not None and answer_scoring.is_correct(gold[q],row['pred']))
        grades.append(dict(question=q,status=row['status'],correct=correct,timely=bool(correct and row['latency_s']<=limit),
                           tokens=row.get('completion_tokens', 0),latency_s=row.get('latency_s')))
    bg = [r for r in jobs if r['stream']=='background' and r['measured']]
    quarters = [phase_background([r for r in bg if r['phase']==s['phase']],limit) for s in trace['schedule'] if s['phase']!='warmup']
    telemetry = json_rows(directory/'server.jsonl')
    counters = [r for r in telemetry if TOKENS in r.get('metrics',{})]
    first, last = counters[0]['at_s'], counters[-1]['at_s']
    energy, reason = power_integral(json_rows(directory/'gpu.jsonl'),first,last)
    timely = sum(v['timely'] for v in grades)
    on_time_bg = sum(v['within_loose'] for v in quarters)
    preemption = 'vllm:num_preemptions_total'
    pre = [r['metrics'][preemption] for r in counters if preemption in r['metrics']]
    if len(pre) < 2 or len({r['question'] for r in grades}) != len(grades):
        raise ValueError('Missing preemption evidence or duplicated target IDs')
    return dict(target_offers=len(grades),correct=sum(r['correct'] for r in grades),timely=timely,statuses=dict(Counter(r['status'] for r in grades)),
                background_offers=len(bg),timely_background=on_time_bg,quarters=quarters,wall_s=last-first,
                whole_server_goodput=(timely+on_time_bg)/(last-first),joules=energy,power_coverage_error=reason,
                joules_per_timely_delivery=energy/(timely+on_time_bg) if energy is not None and timely+on_time_bg else None,
                preemptions=pre[-1]-pre[0],grades=grades)


def run(study):
    root = Path(study['root'])
    inputs = root/'inputs'
    verify_bundle(inputs)
    base = read(study['parent_study'])
    bundle = Path(base['bundle'])
    verify_bundle(bundle)
    sys.path.insert(0,str(bundle/'source'))
    out = root/'attempt-1'
    out.mkdir(exist_ok=False)
    passed, pairs = trigger(Path(study['followup']))
    state = dict(job=os.environ['SLURM_JOB_ID'], status='running', trigger=passed, background_pairs=pairs, completed=[])
    def checkpoint():
        write(out/'execution.json',state)
    checkpoint()
    if not passed:
        state['status']='background_trigger_unmet'
        checkpoint()
        return
    left = subprocess.check_output(['squeue','-h','-j',state['job'],'-o','%L'],text=True)
    deadline = min(time.time()+slurm_seconds(left),base['gpu_cutoff_epoch'])-55
    if deadline-time.time() < 800:
        state['status']='insufficient_time'
        checkpoint()
        return
    def stop(*_):
        raise TimeoutError('Mixed cache study wall cutoff')
    signal.signal(signal.SIGALRM,stop)
    signal.signal(signal.SIGTERM,stop)
    signal.setitimer(signal.ITIMER_REAL,deadline-time.time())
    try:
        assets=Path(base['assets'])
        os.environ.update(HF_HOME=str(assets/'hf-cache'),HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',TOKENIZERS_PARALLELISM='false',
            PYTHONUNBUFFERED='1',OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='2',VLLM_NO_USAGE_STATS='1',DO_NOT_TRACK='1',
            VLLM_USE_FLASHINFER_SAMPLER='0',PYTHONDONTWRITEBYTECODE='1')
        os.environ['PATH']=str(assets/'gpu-env/bin')+os.pathsep+os.environ.get('PATH','')
        import torch
        from load_policy import load_policies
        from matched_real_answers import load_tokenizer
        if torch.cuda.device_count()!=1:
            raise ValueError('Exactly one L40S is required')
        hw=gpu_hardware(torch.cuda.get_device_properties(0))
        if 'L40S' not in hw['gpu']:
            raise ValueError('Expected the L40S family')
        os.environ['LATTE_GPU_UUID']=hw['uuid']
        write(out/'hardware.json',hw)
        tokenizer=load_tokenizer()
        questions=read(bundle/'cohort/plan.json')['questions']
        policy,=[v for v in load_policies(bundle/'policies.json')[1] if v.name=='midpoint-cap']
        trace=read(inputs/'trace.json')
        follow_inputs=Path(study['followup'])/'inputs'
        protocol,cal=read(follow_inputs/'protocol.json'),read(follow_inputs/'calibration.json')
        for factor in (2,1):
            with server(protocol['server_command'],factor,out/f'x{factor}-server') as url:
                measure(url,trace,questions,tokenizer,policy,cal,out/f'x{factor}')
            state['completed'].append(factor)
            checkpoint()
        state['status']='complete'
    except BaseException as exc:
        state.update(status='failed',error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        checkpoint()


def report(study):
    from report_midpoint import validate_allocation
    root,out=Path(study['root']),Path(study['curated_output'])
    out.mkdir(exist_ok=True)
    acct=validate_allocation(root,out)
    base=read(study['parent_study']);bundle=Path(base['bundle'])
    sys.path.insert(0,str(bundle/'source'))
    state=read(root/'attempt-1/execution.json') if (root/'attempt-1/execution.json').exists() else {}
    result=dict(status=state.get('status',acct['State']),gpu_job=acct['JobID'],gpu_seconds=int(acct['ElapsedRaw']),cells={})
    if state.get('completed')==[2,1]:
        trace=read(root/'inputs/trace.json');gold=read(bundle/'cohort/gold.json')
        limit=read(Path(study['followup'])/'inputs/calibration.json')['latency_targets_s'][-1]
        for factor in state['completed']:
            result['cells'][str(factor)]=analyze(root/f'attempt-1/x{factor}',trace,gold,limit)
        a,b=result['cells']['1'],result['cells']['2']
        if [r['question'] for r in a['grades']] != [r['question'] for r in b['grades']]:
            raise ValueError('Paired questions differ')
        result.update(trace_sha256=sha(root/'inputs/trace.json'), hardware=read(root/'attempt-1/hardware.json'),
                      relative_goodput=b['whole_server_goodput']/a['whole_server_goodput']-1)
    write(out/'result.json',result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('run','report'))
    p.add_argument('study',type=Path)
    a=p.parse_args()
    (run if a.command=='run' else report)(read(a.study))
