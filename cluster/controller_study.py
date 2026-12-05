"""Prepare and run the approved, bounded controller width-ablation study.

The input bundle is frozen before submission. The GPU runner never downloads,
tunes policies, or retries a measured comparison. A separate CPU watchdog owns
submission, cancellation, accounting, and CPU collection.
"""
import argparse
import hashlib
import json
import math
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

from run_dynamic_load import MODEL, REVISION, gpu_hardware

SEEDS = [20261204, 20261205, 20261206]
PILOT_CELL_OVERHEAD_S = 72.61024


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    temp = path.with_name('.' + path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    temp.replace(path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def policies(original):
    """Preserve the old policy bytes semantically; append the two frozen variants."""
    return original + [
        dict(kind='threshold', name='two-action-kv', fallback='1:0', max_signal_age_s=5,
             rules=[dict(action='1:2048', kv_below=.5)]),
        dict(kind='mixture', name='mix-two-action-kv', shares={'1:0': .30, '1:2048': .70}),
    ]


def cohort_rows(prompts, labels, excluded, selector):
    eligible = [dict(p, level=labels[p['id']]['level']) for p in prompts if p['id'] not in excluded]
    if len(prompts) != 500 or len(eligible) != 450 or len(excluded) != 50:
        raise ValueError('Expected all 500 prompts and exactly 50 excluded development questions')
    return selector(eligible, 75, 20261203, proportional=True)


def calibration_options(protocol):
    ladder = protocol.get('calibration_ladder')
    if ladder is None:
        return []
    rates = ladder['rates_rps']
    if (not rates or any(type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0 for rate in rates)
            or rates != sorted(set(rates))):
        raise ValueError('Calibration rates must be finite, positive and strictly increasing')
    return ['--rates', *map(str, rates)] + (['--diagnose-anchor'] if ladder.get('diagnose_anchor') else [])


def prepare(study):
    repo, pilot, bundle = (Path(study[k]) for k in ('repo', 'pilot', 'bundle'))
    pipeline = repo / 'tcr_pipeline_full/tcr_pipeline'
    sys.path.insert(0, str(pipeline))
    from matched_real_answers import select_questions
    from load_policy import load_policies
    prompts = read(pilot / 'features/prompts.json')
    chunks = sorted((pipeline / 'tcr_results/main/rollouts_v2').glob('chunk_*.json'))
    labels = {r['id']: r for path in chunks for r in read(path)}
    if {p['id'] for p in prompts} != set(labels):
        raise ValueError('Prompt/label IDs differ')
    excluded = {q['id'] for q in read(pilot / 'cohort/plan.json')['questions']}
    cohort = cohort_rows(prompts, labels, excluded, select_questions)
    bundle.mkdir(parents=True, exist_ok=False)
    (bundle / 'cohort').mkdir()
    write(bundle / 'cohort/plan.json', dict(
        name='75-question controller width ablation', model=MODEL, revision=REVISION,
        seed=20261203, questions=cohort,
        selection='proportional by MATH level among 450 questions excluding the development pilot; '
                  'largest remainders and seeded sample from id-sorted pools; fixed before evaluation answers',
        excluded_ids=sorted(excluded), excluded_plan_sha256=sha(pilot / 'cohort/plan.json'),
        vote_rule='plurality of valid normalized boxes; ties by lowest sample index; all N transports must complete',
        prompts_sha256=sha(pilot / 'features/prompts.json'), label_sha256={p.name: sha(p) for p in chunks}))
    write(bundle / 'cohort/gold.json', {q['id']: labels[q['id']]['gold'] for q in cohort})
    chosen = {q['id'] for q in cohort}
    shutil.copy2(pilot / 'features/prompts.json', bundle / 'prompts.json')
    write(bundle / 'background-prompts.json', [p for p in prompts if p['id'] not in chosen])
    shutil.copy2(pipeline / 'tcr_results/main/lengths_v2.json', bundle / 'lengths.json')
    original = read(pilot / 'policies.json')
    if [p['name'] for p in original] != ['kv-ladder', 'mix-kv-ladder']:
        raise ValueError('Unexpected development policies')
    write(bundle / 'policies.json', policies(original))
    load_policies(bundle / 'policies.json')
    protocol = dict(
        model=MODEL, revision=REVISION, cohort_seed=20261203, questions=75,
        serving_seeds=SEEDS, schedules=['square'], measurement_phases=8,
        actions=['1:0', '4:0', '1:2048'], warmup_s=60, target_fraction=.05,
        calibration_seed=20261201, reference_budget=1024, bootstrap_draws=2000,
        primary='two-action-kv minus 1:0, correct within loose target per token-attributed GPU second',
        background_constraint='failure-aware nearest-rank p95 <= frozen loose target separately for each seed and each arrival phase; '
                              'also report interpolated completed-request p95; failures occupy the infinite tail',
        intervals='paired question bootstrap; all seed replicates stay together; secondary intervals pointwise',
        margin=1.25, pilot_cell_overhead_s=PILOT_CELL_OVERHEAD_S,
        feature_reference=dict(path=str(pilot / 'features/hidden.npz'), sha256=sha(pilot / 'features/hidden.npz')),
        probe_reference=dict(path=str(pilot / 'probe-evaluation/results.json'), sha256=sha(pilot / 'probe-evaluation/results.json')),
        limitations=['MATH-500 has previously been explored; this is not an untouched benchmark',
                     '75 independent questions, repeated serving seeds', 'one GPU and synthetic background',
                     'GPU time attributed by generated tokens; prompt processing is not separately attributed'])
    if 'calibration_ladder' in study:
        protocol['calibration_ladder'] = study['calibration_ladder']
        calibration_options(protocol)
    write(bundle / 'protocol.json', protocol)
    (bundle / 'source').mkdir()
    for path in pipeline.glob('*.py'):
        shutil.copy2(path, bundle / 'source' / path.name)
    (bundle / 'cluster').mkdir()
    for name in ('controller_study.py', 'controller_watchdog.py', 'controller_report.py',
                 'run_dynamic_load.py', 'run_controller_study.sbatch', 'watch_controller_study.sbatch'):
        shutil.copy2(repo / 'cluster' / name, bundle / 'cluster' / name)
    for name in ('design.md', 'approved-plan.md'):
        design = Path(study['root']) / name
        if design.is_file():
            shutil.copy2(design, bundle / name)
            break
    write(bundle / 'provenance.json', dict(
        frozen_unix_s=time.time(), source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip(),
        working_tree_status=subprocess.check_output(['git', 'status', '--porcelain'], cwd=repo, text=True),
        cpu_python=sys.version, study_sha256=sha(Path(study['root']) / 'study.json')))
    write(bundle / 'SHA256.json', {str(p.relative_to(bundle)): sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()})
    # Accidental edits to the submitted code/input snapshot become filesystem errors.
    for path in bundle.rglob('*'):
        if path.is_file():
            path.chmod(0o444)
    print(bundle, flush=True)


def verify_bundle(bundle):
    for name, expected in read(bundle / 'SHA256.json').items():
        if sha(bundle / name) != expected:
            raise ValueError(f'Frozen bundle checksum mismatch: {name}')


def block_seconds(window_s, observed=(), cell_count=8):
    # Only runtime (never measured outcomes) may change admission estimates.
    overhead = max([PILOT_CELL_OVERHEAD_S] + [max(0., value - window_s) for value in observed])
    return cell_count * (window_s + overhead) * 1.25 + 120  # reserve per-block scoring time


def can_start_block(now, deadline, window_s, observed=(), cell_count=8):
    return now + block_seconds(window_s, observed, cell_count) <= deadline


def slurm_seconds(value):
    """Parse squeue %L (days-hours:minutes:seconds, hours:minutes:seconds or minutes:seconds)."""
    value = value.strip()
    if not re.fullmatch(r'(?:\d+-)?\d+:\d+(?::\d+)?', value):
        raise ValueError(f'Cannot establish the actual Slurm time remaining: {value!r}')
    days, clock = value.split('-', 1) if '-' in value else ('0', value)
    parts = [int(part) for part in clock.split(':')]
    if len(parts) == 2:
        parts.insert(0, 0)
    hours, minutes, seconds = parts
    return int(days) * 86400 + hours * 3600 + minutes * 60 + seconds


def run(study, out, wall_seconds):
    repo, assets, bundle = (Path(study[k]) for k in ('repo', 'assets', 'bundle'))
    verify_bundle(bundle)
    source = bundle / 'source'
    python = assets / 'gpu-env/bin/python'
    protocol = read(bundle / 'protocol.json')
    out.mkdir(parents=True, exist_ok=False)
    started = time.time()
    deadline = min(started + wall_seconds, study['gpu_cutoff_epoch']) - 120
    state = dict(status='running', started_unix_s=started, deadline_epoch=deadline,
                 slurm_job_id=os.environ.get('SLURM_JOB_ID'), bundle=str(bundle),
                 bundle_manifest_sha256=sha(bundle / 'SHA256.json'), comparison_started=False,
                 completed_seeds=[], skipped_seeds=[], stages=[], admissions=[])
    env = dict(os.environ, HF_HOME=str(assets / 'hf-cache'), HF_HUB_OFFLINE='1', HF_DATASETS_OFFLINE='1',
               TOKENIZERS_PARALLELISM='false', PYTHONUNBUFFERED='1', OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='2',
               VLLM_NO_USAGE_STATS='1', DO_NOT_TRACK='1', VLLM_USE_FLASHINFER_SAMPLER='0', PYTHONDONTWRITEBYTECODE='1')
    env['PATH'] = str(python.parent) + os.pathsep + env.get('PATH', '')
    active = []

    def save():
        write(out / 'execution.json', state)

    def stop(process):
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        except ProcessLookupError:
            process.wait()

    def stage(name, command, max_seconds=None):
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError('Absolute study GPU deadline reached')
        record = dict(name=name, command=[str(x) for x in command], started_unix_s=time.time())
        state['stages'].append(record)
        save()
        print('STAGE ' + name, flush=True)
        with (out / (name + '.log')).open('w') as log:
            process = subprocess.Popen(record['command'], stdout=log, stderr=subprocess.STDOUT,
                                       env=env, cwd=repo, start_new_session=True)
            active.append(process)
            try:
                code = process.wait(timeout=min(remaining, max_seconds or remaining))
            finally:
                stop(process)
                active.remove(process)
                record.update(finished_unix_s=time.time(), exit_code=process.returncode)
                save()
        if code:
            raise RuntimeError(f'{name} exited {code}; see {name}.log')

    previous = signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(143))
    save()
    try:
        if started >= study['queue_cutoff_epoch']:
            raise RuntimeError('Allocation started after the approved queue cutoff; releasing without experiments')
        job_id = os.environ.get('SLURM_JOB_ID', '')
        if not job_id.isdigit():
            raise RuntimeError('The bounded study requires its own Slurm allocation')
        remaining_text = subprocess.check_output(['squeue', '-h', '-j', job_id, '-o', '%L'], text=True, timeout=15)
        granted_remaining = slurm_seconds(remaining_text)
        # Backfill may grant less than the requested maximum when TimeMin is set.
        # Slurm's actual limit, the cumulative request cap and the absolute cutoff all apply.
        deadline = min(deadline, time.time() + granted_remaining - 120)
        state.update(deadline_epoch=deadline, slurm_time_left_at_start_s=granted_remaining,
                     slurm_cpus_per_task=os.environ.get('SLURM_CPUS_PER_TASK'),
                     slurm_mem_per_node_mib=os.environ.get('SLURM_MEM_PER_NODE'))
        save()
        import torch
        if torch.cuda.device_count() != 1:
            raise RuntimeError('Exactly one Slurm-assigned GPU is required')
        hardware = gpu_hardware(torch.cuda.get_device_properties(0))
        hardware_ladders = protocol.get('calibration_by_gpu')
        calibration_protocol = protocol
        if hardware_ladders:
            families = [family for family in hardware_ladders if re.search(r'\b'+re.escape(family)+r'\b', hardware['gpu'], re.IGNORECASE)]
            if len(families) != 1:
                raise RuntimeError(f'Unregistered GPU for this study: {hardware["gpu"]}')
            state['gpu_family'] = families[0]
            calibration_protocol = dict(protocol, calibration_ladder=hardware_ladders[families[0]])
        elif 'A6000' not in hardware['gpu']:
            raise RuntimeError(f'Wrong GPU type: {hardware["gpu"]}')
        write(out / 'hardware.json', hardware)
        env['LATTE_GPU_UUID'] = hardware['uuid']
        stage('environment', [python, '-m', 'pip', 'freeze'], 60)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        url = f'http://127.0.0.1:{port}'
        command = [str(assets / 'gpu-env/bin/vllm'), 'serve', MODEL, '--revision', REVISION,
                   '--tokenizer-revision', REVISION, '--dtype', 'bfloat16', '--max-model-len', '5120',
                   '--max-num-seqs', '128', '--kv-cache-memory-bytes', '6383992832', '--block-size', '16',
                   '--served-model-name', 'm', '--host', '127.0.0.1', '--port', str(port),
                   '--enable-prefix-caching', '--seed', '20261104']
        state['server_command'] = command
        save()
        with (out / 'server.log').open('w') as log:
            server = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                      env=env, cwd=repo, start_new_session=True)
        active.append(server)
        ready_deadline = min(time.time() + 900, deadline)
        while time.time() < ready_deadline:
            if server.poll() is not None:
                raise RuntimeError(f'vLLM exited {server.returncode}; see server.log')
            try:
                with urllib.request.urlopen(url + '/health', timeout=2) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(2)
        else:
            raise TimeoutError('vLLM readiness timed out')
        cache = re.search(r'GPU KV cache size:\s*([\d,]+) tokens', (out / 'server.log').read_text())
        if not cache or int(cache[1].replace(',', '')) != 55664:
            raise RuntimeError('Could not verify the frozen 55,664-token KV cache capacity from server.log')
        hardware['kv_cache_tokens_actual'] = int(cache[1].replace(',', ''))
        write(out / 'hardware.json', hardware)
        stage('calibration', [python, source / '13_sustained_calibration.py', '--url', url, '--model', 'm',
              '--lengths', bundle / 'lengths.json', '--prompts', bundle / 'background-prompts.json',
              '--hardware-json', out / 'hardware.json', '--reference-budget', 1024, '--seed', 20261201,
              '--output', out / 'calibration', *calibration_options(calibration_protocol)])
        calibration = read(out / 'calibration/calibration.json')
        if calibration['status'] != 'complete' or not all(calibration.get(k) for k in ('light_rate_rps', 'contended_rate_rps')):
            raise RuntimeError('Calibration did not establish both frozen rates; no comparison permitted')
        recorded = protocol.get('recorded_arrivals')
        recorded_base = bundle
        target_fraction = protocol['target_fraction']
        if 'pressure_qualification' in protocol:
            pressure_dir = out / 'pressure-qualification'
            stage('pressure-qualification', [python, bundle / 'cluster/pressure_workload.py', '--url', url,
                  '--bundle', bundle, '--calibration', out / 'calibration/calibration.json', '--out', pressure_dir])
            qualification = read(pressure_dir / 'qualification.json')
            if qualification['status'] != 'qualified':
                state.update(status='pressure_unverified', skipped_seeds=protocol['serving_seeds'])
                return
            recorded = qualification['chosen']
            if 'target_reference_ceiling' in protocol:
                recorded_base = pressure_dir / 'layouts'
                target_fraction *= min(1., protocol['target_reference_ceiling']/calibration['contended_rate_rps'])
                if not math.isclose(target_fraction, qualification['active_target_fraction']):
                    raise ValueError('Qualified target rate differs from the registered scaling rule')
            if recorded not in {r['layout'] for r in protocol['pressure_qualification']['candidates']} or sha(recorded_base / recorded) != qualification['layout_sha256']:
                raise ValueError('Qualified workload differs from the frozen candidates')
            state.update(recorded_arrivals=recorded, pressure_multiplier=qualification['high_multiplier'],active_target_fraction=target_fraction)
        window_s = protocol.get('questions_per_block', protocol['questions']) / (target_fraction * calibration['contended_rate_rps'])
        cell_count = 1 + len(protocol['actions']) + len(read(bundle / 'policies.json'))
        state.update(window_s=window_s, phase_seconds=window_s / protocol['measurement_phases'])
        observed = []
        schedule_args = (['--recorded-arrivals', recorded_base / recorded] if recorded else
                         ['--schedules', 'square', '--phase-s', state['phase_seconds']])
        for index, seed in enumerate(protocol['serving_seeds']):
            now = time.time()
            admitted = can_start_block(now, deadline, window_s, observed, cell_count)
            state['admissions'].append(dict(seed=seed, at_unix_s=now, deadline_epoch=deadline,
                                           required_seconds=block_seconds(window_s, observed, cell_count), admitted=admitted))
            if not admitted:
                state['skipped_seeds'] = protocol['serving_seeds'][index:]
                save()
                break
            state['comparison_started'] = True
            save()
            matched = out / 'runs' / f'seed-{seed}'
            block_start = time.time()
            stage(f'matched-{seed}', [python, source / '15_matched_real_answers.py', 'run', '--url', url, '--model', 'm',
                  '--plan', bundle / 'cohort/plan.json', '--calibration', out / 'calibration/calibration.json',
                  '--lengths', bundle / 'lengths.json', '--prompts', bundle / 'prompts.json',
                  '--hardware-json', out / 'hardware.json', '--out', matched,
                  '--actions', *protocol['actions'], '--policies', bundle / 'policies.json',
                  '--seeds', seed, *schedule_args, '--warmup', protocol.get('warmup_s', 60),
                  '--target-fraction', target_fraction,
                  '--deadline-epoch', deadline])
            manifest = read(matched / 'manifest.json')
            if manifest['status'] != 'complete':
                state['skipped_seeds'] = protocol['serving_seeds'][index:]
                break
            observed.append((time.time() - block_start) / cell_count)
            state['completed_seeds'].append(seed)
            save()
            stage(f'score-{seed}', [python, source / '15_matched_real_answers.py', 'score', '--out', matched,
                                   '--gold', bundle / 'cohort/gold.json', '--draws', protocol['bootstrap_draws']])
        state['status'] = 'complete' if state['completed_seeds'] == protocol['serving_seeds'] else 'partial_deadline'
    except BaseException as exc:
        state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        for process in reversed(active):
            stop(process)
        signal.signal(signal.SIGTERM, previous)
        state['finished_unix_s'] = time.time()
        save()
        print(f'STUDY {state["status"]}: {out}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['prepare', 'run'])
    p.add_argument('--study', type=Path, required=True)
    p.add_argument('--out', type=Path)
    p.add_argument('--wall-seconds', type=int, default=18000)
    args = p.parse_args()
    study = read(args.study)
    if args.command == 'prepare':
        prepare(study)
    else:
        if args.out is None:
            p.error('--out is required for run')
        run(study, args.out.resolve(), args.wall_seconds)


if __name__ == '__main__':
    main()
