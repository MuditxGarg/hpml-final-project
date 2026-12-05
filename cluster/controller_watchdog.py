"""CPU-only watchdog for the approved study; cancels only its recorded GPU job."""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from controller_study import read, verify_bundle, write

ACTIVE = {'PENDING', 'RUNNING', 'CONFIGURING', 'COMPLETING', 'SUSPENDED', 'RESIZING'}


def command(args):
    return subprocess.check_output([str(a) for a in args], text=True, timeout=30).strip()


def accounting(job_id):
    result = command(['sacct', '-n', '-P', '-j', job_id, '--format=JobIDRaw,State,ElapsedRaw,Start,End,AllocTRES,ExitCode'])
    rows = []
    for line in result.splitlines():
        fields = line.split('|')
        if fields[0] == str(job_id):
            rows.append(dict(job_id=fields[0], state=fields[1].split()[0], elapsed_s=int(fields[2] or 0),
                             start=fields[3], end=fields[4], alloc_tres=fields[5], exit_code=fields[6]))
    return rows[0] if rows else None


def allocation_seconds(study, now, used):
    return max(0, math.floor(min(study['gpu_budget_seconds'] - used, study['gpu_cutoff_epoch'] - now) / 60) * 60)


def cancellation_reason(study, now, state, elapsed_s, used_before=0):
    if state == 'PENDING' and now >= study['queue_cutoff_epoch']:
        return 'queue cutoff reached'
    if state in ACTIVE and now >= study['gpu_cutoff_epoch'] - 45:
        return 'absolute GPU cutoff (45-second release reserve)'
    if state in ACTIVE and used_before + elapsed_s >= study['gpu_budget_seconds'] - 45:
        return 'cumulative GPU budget (45-second release reserve)'
    return None


def retry_allowed(attempts, max_attempts):
    if len(attempts) >= max_attempts:
        return False
    for attempt in attempts:
        if attempt.get('accounting', {}).get('state') in ACTIVE or not attempt.get('accounting'):
            return False
        execution = Path(attempt['output']) / 'execution.json'
        if execution.exists():
            state = read(execution)
            if state.get('comparison_started') or state.get('status') != 'failed':
                return False
            calibration = Path(attempt['output']) / 'calibration/calibration.json'
            if calibration.exists() and read(calibration).get('status', '').startswith('no '):
                return False  # a failed rate-selection criterion is not a repairable setup error
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', type=Path, required=True)
    args = parser.parse_args()
    study = read(args.study)
    root, bundle = Path(study['root']), Path(study['bundle'])
    verify_bundle(bundle)
    state_path = root / 'watchdog.json'
    state = read(state_path) if state_path.exists() else dict(attempts=[])
    state.update(watchdog_job_id=os.environ.get('SLURM_JOB_ID'), watchdog_pid=os.getpid(), status='starting')
    # Refresh recorded job accounting before any retry admission.
    for item in state['attempts']:
        item['accounting'] = accounting(item['job_id'])
    if state['attempts'] and not retry_allowed(state['attempts'], study['max_attempts']):
        raise RuntimeError('No retry allowed: measured comparisons started, allocation active, calibration rule failed, or attempts exhausted')
    used = sum(a['accounting']['elapsed_s'] for a in state['attempts'])
    wall = allocation_seconds(study, time.time(), used)
    if time.time() >= study['queue_cutoff_epoch'] or wall < 600:
        state.update(status='not_submitted_deadline', updated_unix_s=time.time())
        write(state_path, state)
        return
    attempt_number = len(state['attempts']) + 1
    out = root / f'attempt-{attempt_number}'
    job_id = None
    previous = signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(143))
    try:
        submission = ['sbatch', '--parsable', '--job-name=latte-width-' + str(int(study['started_epoch'])),
                      '--time=' + str(wall // 60), '--chdir=' + study['repo'],
                      '--output=' + str(root / f'gpu-attempt-{attempt_number}-%j.out'),
                      '--error=' + str(root / f'gpu-attempt-{attempt_number}-%j.err'),
                      bundle / 'cluster/run_controller_study.sbatch',
                      Path(study['assets']) / 'gpu-env/bin/python', bundle / 'cluster/controller_study.py',
                      args.study.resolve(), out, wall]
        job_id = command(submission).split(';')[0]
        if not job_id.isdigit():
            raise ValueError(f'Unexpected sbatch job ID: {job_id!r}')
        item = dict(job_id=job_id, output=str(out), submitted_unix_s=time.time(), requested_seconds=wall,
                    bundle=str(bundle), command=[str(x) for x in submission])
        state['attempts'].append(item)
        state['status'] = 'monitoring'
        write(state_path, state)
        print(f'GPU_JOB {job_id} OUTPUT {out} LIMIT {wall}s', flush=True)
        while True:
            now = time.time()
            # Queue state is immediate; accounting can lag after submission/termination.
            queue = command(['squeue', '-h', '-j', job_id, '-o', '%T|%M|%R'])
            row = accounting(job_id)
            current = queue.split('|')[0] if queue else (row or {}).get('state', 'UNKNOWN')
            item.update(queue=queue, accounting=row, last_state=current)
            state['updated_unix_s'] = now
            write(state_path, state)
            reason = cancellation_reason(study, now, current, (row or {}).get('elapsed_s', 0), used)
            if reason:
                command(['scancel', job_id])
                item['cancel_reason'] = reason
                write(state_path, state)
            if not queue and row and current not in ACTIVE:
                break
            if now > study['gpu_cutoff_epoch'] + 30:
                command(['scancel', job_id])
                raise RuntimeError('GPU job still lacks confirmed terminal accounting after cutoff')
            time.sleep(20)
        state.update(status='gpu_terminal', gpu_elapsed_seconds=used + item['accounting']['elapsed_s'])
        write(state_path, state)
    finally:
        signal.signal(signal.SIGTERM, previous)
        # Also covers watchdog failure/preemption: never strand our GPU allocation.
        if job_id:
            try:
                remaining = command(['squeue', '-h', '-j', job_id, '-o', '%T'])
                if remaining:
                    command(['scancel', job_id])
                    state['watchdog_cleanup_cancelled'] = job_id
            except Exception as exc:
                state['cleanup_error'] = repr(exc)
        state['updated_unix_s'] = time.time()
        write(state_path, state)
    # The GPU is released before pooled scoring and figures. This process has no GPU request.
    with (root / f'collect-attempt-{attempt_number}.log').open('w') as log:
        code = subprocess.call([str(Path(study['repo']) / '.venv/bin/python'),
                                str(bundle / 'cluster/controller_report.py'), '--study', str(args.study)],
                               stdout=log, stderr=subprocess.STDOUT, cwd=study['repo'])
    state.update(status='complete' if code == 0 else 'collection_failed', collector_exit_code=code,
                 updated_unix_s=time.time())
    write(state_path, state)
    print('WATCHDOG ' + state['status'], flush=True)


if __name__ == '__main__':
    main()
