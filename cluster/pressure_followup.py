"""Finish omitted L40S panels and compare two KV cache sizes under the same pressure trace."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from controller_study import read, sha, slurm_seconds, verify_bundle, write
from pressure_workload import qualifies, queue_evidence
from run_dynamic_load import gpu_hardware


SINGLE_BYTES = 6383992832
CACHE_SEEDS = (20261401, 20261402, 20261403, 20261404)
CACHE_ORDERS = ((1, 2), (2, 1), (2, 1), (1, 2))


def options(bundle, calibration, layout, fraction, warmup):
    return ['--plan', str(bundle/'cohort/plan.json'), '--lengths', str(bundle/'lengths.json'),
            '--prompts', str(bundle/'prompts.json'), '--calibration', str(calibration),
            '--policies', str(bundle/'policies.json'), '--recorded-arrivals', str(layout),
            '--actions', '1:0', '--target-fraction', str(fraction), '--warmup', str(warmup)]


def freeze(parent_study, destination):
    parent = read(parent_study)
    root, bundle = Path(parent['root']), Path(parent['bundle'])
    verify_bundle(bundle)
    sys.path.insert(0, str(bundle/'source'))
    from matched_real_answers import build_parser, context
    from prepare_queued_midpoint import arrival_block, cell_orders
    from recorded_arrivals import recorded_block

    inputs = destination/'inputs'
    inputs.mkdir(parents=True, exist_ok=False)
    wave = root/'attempt-1/pressure-qualification'
    q = read(wave/'qualification.json')
    if q['status'] != 'qualified':
        raise ValueError('A qualified parent waveform is required')
    selected = wave/'layouts'/q['chosen']
    if sha(selected) != q['layout_sha256']:
        raise ValueError('Selected waveform checksum differs')
    cal = inputs/'calibration.json'
    shutil.copyfile(root/'attempt-1/calibration/calibration.json', cal)
    shutil.copyfile(root/'attempt-1/hardware.json', inputs/'reference-hardware.json')
    shutil.copyfile(selected, inputs/'selected-arrivals.json')
    parent_protocol = read(bundle/'protocol.json')
    scale = read(wave/'active-layouts.json')['background_count_scale']
    panels = read(bundle/'cohort/plan.json')['panels']
    layout = read(selected)
    layout['blocks'] = {str(seed): arrival_block(seed, panels[0], round(100*q['high_multiplier']),
                        cell_orders()[0], 1, background_scale=scale) for seed in CACHE_SEEDS}
    write(inputs/'cache-arrivals.json', layout)
    args, _ = build_parser()
    args = args.parse_args(['run', *options(bundle, cal, inputs/'cache-arrivals.json', q['active_target_fraction'],
                           parent_protocol['warmup_s']), '--hardware-json', str(inputs/'reference-hardware.json'), '--out', str(destination)])
    ctx = context(args)
    for seed in CACHE_SEEDS:
        trace, _ = recorded_block(ctx, seed, args.warmup)
        write(inputs/f'cache-trace-{seed}.json', trace)
    pilot_seeds = parent_protocol['pressure_qualification']['seeds']
    for seed in pilot_seeds:
        shutil.copyfile(wave/f'{selected.stem}-{seed}-trace.json', inputs/f'pilot-trace-{seed}.json')
    for f in ('continuation-design.md', 'cache-design.md'):
        shutil.copyfile(Path(parent['curated_output'])/f, inputs/f)
    for f in ('pressure_followup.py','report_pressure_followup.py'):
        shutil.copyfile(Path(__file__).with_name(f), inputs/f)
    write(inputs/'protocol.json', dict(cache_seeds=CACHE_SEEDS, cache_orders=CACHE_ORDERS, pilot_seeds=pilot_seeds,
          primary_seeds=parent_protocol['serving_seeds'], warmup_s=args.warmup, target_fraction=q['active_target_fraction'],
          parent_layout_sha256=sha(selected), parent_manifest_sha256=sha(bundle/'SHA256.json'),
          server_command=read(root/'attempt-1/execution.json')['server_command']))
    write(inputs/'SHA256.json', {f.name: sha(f) for f in sorted(inputs.iterdir())})
    for f in inputs.iterdir():
        f.chmod(0o444)
    study = dict(root=str(destination.resolve()), parent_study=str(parent_study.resolve()), inputs=str(inputs.resolve()),
                 curated_output=str(Path(parent['curated_output'])/'followup'), gpu_cutoff_epoch=parent['gpu_cutoff_epoch'])
    write(destination/'study.json', study)
    return study


def pending_panels(protocol, parent_state, parent_runs):
    planned = protocol['primary_seeds']
    complete = parent_state['completed_seeds']
    if parent_state['status'] == 'complete' and complete == planned:
        return []
    if parent_state['status'] != 'partial_deadline' or complete != planned[:len(complete)]:
        raise ValueError('Parent did not end normally with a complete prefix of panels')
    tail = planned[len(complete):]
    if tail != parent_state['skipped_seeds']:
        raise ValueError('Parent missing-panel ledger differs from the registered order')
    for seed in tail:
        block = parent_runs/f'seed-{seed}'
        if (block/'scored.jsonl').exists() or any(block.glob('seed-*/cell-*.jsonl')):
            raise ValueError(f'Missing panel {seed} already contains measured serving cells')
    return tail


@contextmanager
def server(command, factor, directory):
    directory.mkdir(parents=True, exist_ok=False)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    cmd = list(command)
    cmd[cmd.index('--port')+1] = str(port)
    cmd[cmd.index('--kv-cache-memory-bytes')+1] = str(SINGLE_BYTES * factor)
    log = directory/'server.log'
    write(directory/'command.json', cmd)
    with log.open('w') as fp:
        proc = subprocess.Popen(cmd, stdout=fp, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        until = time.monotonic() + 420
        while time.monotonic() < until:
            if proc.poll() is not None:
                raise RuntimeError(f'Model server exited {proc.returncode}. See {log}')
            try:
                with urllib.request.urlopen(url+'/health', timeout=2) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(1)
        else:
            raise TimeoutError('Model server failed to become ready')
        cap = re.search(r'GPU KV cache size:\s*([\d,]+) tokens', log.read_text())
        if not cap or int(cap[1].replace(',', '')) != 55664*factor:
            raise RuntimeError('Unexpected actual KV cache size')
        yield url
    finally:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=16)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        except ProcessLookupError:
            proc.wait()


def background_cell(trace, url, output, calibration):
    from matched_serving import run_cell, wait_idle
    from profiling_pass import Sampler, summarize_cell
    from sustained_calibration import write_rows
    output.mkdir(exist_ok=False)
    wait_idle(url)
    sampler = Sampler(url, 1, gpu=True)
    sampler.start()
    try:
        jobs = run_cell(trace, url, 'm', 0, 0, calibration['reference_budget'], timeout_s=120, drain_s=120, max_inflight=512)
    finally:
        sampler.stop()
    wait_idle(url)
    write_rows(output/'jobs.jsonl', jobs)
    write_rows(output/'server.jsonl', sampler.server)
    write_rows(output/'gpu.jsonl', sampler.device)
    if len(jobs) != len(trace['events']) or any(any(row.get(k) != v for k,v in e.items()) for row,e in zip(jobs,trace['events'])):
        raise ValueError('Changed scheduled background offers')
    if any(j['stream'] == 'target' and j['status'] != 'not_offered_control' for j in jobs):
        raise ValueError('A background-only cell served a target')
    stages = queue_evidence(sampler.server, trace['schedule'])
    bg = [j for j in jobs if j['measured'] and j['stream'] == 'background']
    result = dict(qualified=qualifies(stages, bg), phases=stages, offered=len(bg),
                  profile=summarize_cell(jobs, sampler.server, sampler.device, trace, calibration['latency_targets_s']))
    write(output/'summary.json', result)
    return result['qualified']


def run(study):
    root, inputs = Path(study['root']), Path(study['inputs'])
    parent = read(study['parent_study'])
    bundle, parent_run = Path(parent['bundle']), Path(parent['root'])/'attempt-1'
    verify_bundle(bundle)
    verify_bundle(inputs)
    protocol = read(inputs/'protocol.json')
    cal = read(inputs/'calibration.json')
    if sha(bundle/'SHA256.json') != protocol['parent_manifest_sha256'] or sha(inputs/'selected-arrivals.json') != protocol['parent_layout_sha256']:
        raise ValueError('Parent serving sources or waveform changed')
    parent_state = read(parent_run/'execution.json')
    tail = pending_panels(protocol, parent_state, parent_run/'runs')
    sys.path.insert(0, str(bundle/'source'))
    job = os.environ['SLURM_JOB_ID']
    left = subprocess.check_output(['squeue', '-h', '-j', job, '-o', '%L'], text=True)
    deadline = min(study['gpu_cutoff_epoch'], time.time() + slurm_seconds(left)) - 75
    out = root/'attempt-1'
    out.mkdir(exist_ok=False)
    state = dict(status='running', job=job, started_epoch=time.time(), deadline_epoch=deadline,
                 parent_status=parent_state['status'], missing_panels=tail, qualified_pilots=[], completed_seeds=[], cache_pairs=[], cache_cells=[])
    def save():
        write(out/'execution.json', state)
    def interrupt(*_):
        raise TimeoutError('Follow-up allocation deadline')
    save()
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGALRM, interrupt)
    signal.setitimer(signal.ITIMER_REAL, max(.01, deadline - time.time()))
    try:
        if time.time() >= deadline - 1200:
            state['status'] = 'insufficient_time'
            return
        assets = Path(parent['assets'])
        os.environ.update(HF_HOME=str(assets/'hf-cache'), HF_HUB_OFFLINE='1', HF_DATASETS_OFFLINE='1',
            TOKENIZERS_PARALLELISM='false', PYTHONUNBUFFERED='1', OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='2',
            VLLM_NO_USAGE_STATS='1', DO_NOT_TRACK='1', VLLM_USE_FLASHINFER_SAMPLER='0', PYTHONDONTWRITEBYTECODE='1')
        os.environ['PATH'] = str(assets/'gpu-env/bin') + os.pathsep + os.environ.get('PATH', '')
        import torch
        if torch.cuda.device_count() != 1:
            raise ValueError('Exactly one assigned L40S is required')
        hw = gpu_hardware(torch.cuda.get_device_properties(0))
        if hw['gpu'] != read(inputs/'reference-hardware.json')['gpu'] or 'L40S' not in hw['gpu']:
            raise ValueError('The allocated GPU differs from the requested L40S family')
        write(out/'hardware.json', hw)
        os.environ['LATTE_GPU_UUID'] = hw['uuid']
        parent_cells = [c['cell_wall_s'] for f in (parent_run/'runs').glob('seed-*/seed-*-recorded/cells.json') for c in read(f)]
        cell_budget = max([255] + parent_cells) + 8
        block_budget = 5*cell_budget + 40
        state['estimated_cell_seconds'] = cell_budget
        python = assets/'gpu-env/bin/python'
        script = bundle/'source/15_matched_real_answers.py'
        if tail and deadline-time.time() >= 150 + 2*cell_budget + block_budget:
            with server(protocol['server_command'], 1, out/'tail-server') as url:
                for seed in protocol['pilot_seeds']:
                    passed = background_cell(read(inputs/f'pilot-trace-{seed}.json'), url, out/f'pilot-{seed}', cal)
                    if not passed:
                        state['pilot_failure'] = seed
                        break
                    state['qualified_pilots'].append(seed)
                    save()
                if state['qualified_pilots'] == protocol['pilot_seeds']:
                    for seed in tail:
                        if deadline-time.time() < block_budget:
                            break
                        dest = out/'runs'/f'seed-{seed}'
                        cmd = [python, script, 'run', *options(bundle, inputs/'calibration.json', inputs/'selected-arrivals.json',
                               protocol['target_fraction'], protocol['warmup_s']), '--url', url, '--model', 'm',
                               '--hardware-json', out/'hardware.json', '--out', dest, '--seeds', str(seed), '--deadline-epoch', str(deadline)]
                        with (out/f'tail-{seed}.log').open('w') as fp:
                            subprocess.run(cmd, check=True, stdout=fp, stderr=subprocess.STDOUT)
                            if read(dest/'manifest.json')['status'] != 'complete':
                                break
                            subprocess.run([python,script,'score','--out',dest,'--gold',bundle/'cohort/gold.json','--draws','1000'],
                                           check=True, stdout=fp, stderr=subprocess.STDOUT)
                        state['completed_seeds'].append(seed)
                        save()
        if 'pilot_failure' in state:
            state['status'] = 'continuation_pressure_unverified'
            return
        startup_budget = 100
        for index, (seed, order) in enumerate(zip(protocol['cache_seeds'], protocol['cache_orders'])):
            if index % 2 == 0 and deadline-time.time() < 4*(cell_budget + startup_budget) + 45:
                break
            trace = read(inputs/f'cache-trace-{seed}.json')
            for factor in order:
                name = f'cache-{seed}-x{factor}'
                start = time.time()
                with server(protocol['server_command'], factor, out/(name+'-server')) as url:
                    startup_budget = max(startup_budget, time.time()-start+10)
                    background_cell(trace, url, out/name, cal)
                state['cache_cells'].append(name)
                save()
            state['cache_pairs'].append(seed)
            save()
        state['status'] = 'finished'
    except BaseException as exc:
        state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        state['finished_epoch'] = time.time()
        save()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    prepare = sub.add_parser('freeze')
    prepare.add_argument('parent_study', type=Path)
    prepare.add_argument('destination', type=Path)
    execute = sub.add_parser('run')
    execute.add_argument('study', type=Path)
    a = p.parse_args()
    if a.command == 'freeze':
        freeze(a.parent_study, a.destination)
    else:
        run(read(a.study))
