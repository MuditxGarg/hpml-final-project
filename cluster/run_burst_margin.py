"""Submit registered L40S burst stages, independently audit them and advance within the start budget."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import fcntl
import math
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
from xml.etree import ElementTree

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from publish_capacity_confirmation import accounting
from report_capacity_confirmation import read_csv, write_gzip
from report_lower_burst_capacity import audit_lane


KNOWN = [f'original-{i}' for i in (1, 2, 3, 4)] + ['old-1', 'old-2']
SCREEN = [f'screen-{i}-rep{rep}' for rep in (1, 2) for i in (3, 4)]
DIFFICULT_500 = [f'old-{i}-r500-rep{rep}' for rep in (1, 2) for i in (4, 3)]


def p95(row):
    return float(row['unconditional_p95_s'] or 'inf')


def advance(stage, intervals):
    rate = 'r500' if stage in ('repeat500', 'known500', 'rescue500') else 'r550'
    misses = [q for q in intervals if q['load'] == rate and q['meets_loose'] == 'False']
    if stage == 'screen':
        if misses:
            return 'repeat500', DIFFICULT_500
        return 'known550', [k + '-r550' for k in KNOWN]
    if stage == 'known550':
        if not misses:
            return 'fresh550', [f'new-{i}-r550' for i in (1, 2, 3, 4)]
        failed = list(dict.fromkeys(f"{q['family']}-{q['excerpt']}-r500"
                                    for q in sorted(misses, key=p95, reverse=True)))
        return 'rescue500', (failed + DIFFICULT_500)[:4]
    if stage == 'repeat500' and not misses:
        return 'known500', [k + '-r500' for k in KNOWN]
    return None, []


def check_suite(root):
    suite = ElementTree.parse(root / 'cpu-tests.xml').find('testsuite')
    if suite is None or int(suite.attrib['tests']) < 1 or any(int(suite.attrib[k]) for k in ('errors', 'failures', 'skipped')):
        raise ValueError('The CPU regression suite did not pass')
    return int(suite.attrib['tests'])


def job_states(ids):
    args = ['sacct', '-n', '-X', '-P', '-j', ','.join(ids), '-o', 'JobIDRaw,State%40,ExitCode,ElapsedRaw,NodeList']
    rows = [line.split('|') for line in subprocess.check_output(args, text=True).splitlines()]
    return {job: dict(state=state, exit_code=code, elapsed_s=elapsed, nodes=nodes)
            for job, state, code, elapsed, nodes in rows if job in ids}


def register(root, ledger, key, options, **fields):
    if key in ledger:
        return ledger[key]['job']
    log = root / 'logs' / (key + '-%j')
    command = ['sbatch', '--parsable', '--no-requeue', '--account=edu', '--job-name=hpml-margin-' + key,
               '--output=' + str(log) + '.out', '--error=' + str(log) + '.err', *options]
    job = subprocess.check_output(command, text=True).strip().split(';')[0]
    if not job.isdigit():
        raise ValueError('Unexpected sbatch response ' + job)
    ledger[key] = dict(job=job, **fields, command=command)
    write(root / 'jobs.json', ledger)
    print(f'Submitted {key} as {job}', flush=True)
    return job


def cpu_options(study, action):
    root = Path(study['root'])
    sources = root / 'screen-3-rep1/inputs/source'
    cmd = ['env', 'PYTHONDONTWRITEBYTECODE=1', 'OMP_NUM_THREADS=2', 'OPENBLAS_NUM_THREADS=2', 'MKL_NUM_THREADS=2',
           'PYTHONPATH=' + str(root / 'reporting') + ':' + str(sources),
           sys.executable, '-B', '-u', str(root / 'reporting/run_burst_margin.py'), action, str(root / 'study.json')]
    return ['--partition=edu1,short', '--qos=free', '--cpus-per-task=2', '--mem=7G', '--time=00:20:00',
            '--chdir=' + study['repo'], '--wrap=' + shlex.join(cmd)]


def submit_stage(study, protocol, stage, names):
    root = Path(study['root'])
    available = {v['lane']: v for v in protocol['lanes']}
    with (root / 'submission.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = read(root / 'jobs.json') if (root / 'jobs.json').exists() else {}
        used = sum(v['starts'] for v in ledger.values() if v['kind'] == 'gpu')
        added = sum(len(available[name]['order']) for name in names if name not in ledger)
        if len(names) != len(set(names)) or used + added > protocol['start_limit']:
            raise ValueError('Stage exceeds the registered GPU start budget')
        registry = root / (stage + '-lanes.json')
        if registry.exists() and read(registry) != names:
            raise ValueError('Stage already registered with different inputs')
        write(registry, names)
        jobs = []
        for pos, name in enumerate(names):
            lane = available[name]
            if name in ledger and ledger[name]['stage'] != stage:
                raise ValueError('Lane already assigned to another stage')
            starts = len(lane['order'])
            slot = pos + pos // 2 if stage == 'screen' else pos
            partition, qos = ('short', 'free') if slot % 2 == 0 else ('burst', 'burst')
            limit, minimum = ('32', '26') if starts == 2 else ('18', '14')
            options = ['--partition=' + partition, '--qos=' + qos, '--gres=gpu:l40s:1', '--cpus-per-task=8',
                       '--mem=10G', '--time=00:' + limit + ':00', '--time-min=00:' + minimum + ':00',
                       str(root / 'run.sbatch'), str(Path(study['assets']) / 'gpu-env/bin/python'), str(root / name)]
            jobs.append(register(root, ledger, name, options, kind='gpu', stage=stage, starts=starts))
        if 'gate-' + stage not in ledger:
            # Omit jobs that have already left the scheduler's dependency cache on a resumed submission.
            states = job_states(jobs)
            pending = [j for j in jobs if states.get(j, {}).get('state') not in
                       ('COMPLETED', 'FAILED', 'OUT_OF_MEMORY', 'PREEMPTED', 'NODE_FAIL', 'TIMEOUT', 'CANCELLED')]
            deps = ['--dependency=afterany:' + ':'.join(pending)] if pending else []
            register(root, ledger, 'gate-' + stage, deps + cpu_options(study, stage), kind='audit', stage=stage)
        if stage == 'screen':
            start = (root / 'cpu-job.json').stat().st_mtime
            when = datetime.fromtimestamp(start + 6*3600).strftime('%Y-%m-%dT%H:%M:%S')
            register(root, ledger, 'six-hour', ['--begin=' + when, *cpu_options(study, 'snapshot')], kind='snapshot')


def snapshot(study):
    root = Path(study['root'])
    ledger = read(root / 'jobs.json')
    jobs = {name: entry['job'] for name, entry in ledger.items()}
    jobs['cpu-tests'] = read(root / 'cpu-job.json')['job']
    if (root / 'preparation-job.json').exists():
        jobs['input-preparation'] = read(root / 'preparation-job.json')['job']
    states = job_states(list(jobs.values()))
    stamp = datetime.now(timezone.utc).isoformat()
    lines = ['# Six-hour burst study status', '', f'Observed at {stamp}.', '',
             '| Job | Slurm ID | State | Elapsed seconds |', '|---|---:|---|---:|']
    for name, job in jobs.items():
        state = states.get(job, {})
        lines.append(f"| {name} | {job} | {state.get('state', 'unreported')} | {state.get('elapsed_s', '')} |")
    decisions = sorted((root / 'stages').glob('*/decision.json'))
    for path in decisions:
        summary = read(path)
        lines.extend(['', f"Verified {summary['stage']} on {summary['starts']} server starts."])
        for c in summary['conditions']:
            lines.append(f"- {c['rate']} reference requests/s passed {c['passed']}/{c['intervals']} intervals.")
    if not decisions:
        lines.extend(['', 'The first stage audit is pending.'])
    path = root / 'six-hour-status.md'
    path.write_text('\n'.join(lines) + '\n')
    shutil.copyfile(path, Path(study['curated_output']) / path.name)


def summarize(data, limit):
    output = []
    for rate in sorted({c['load'] for c in data['cells']}, reverse=True):
        cells = [c for c in data['cells'] if c['load'] == rate]
        intervals = [q for q in data['intervals'] if q['load'] == rate]
        if len(intervals) != 12 * len(cells):
            raise ValueError('Wrong interval count')
        worst = max(map(p95, intervals))
        def total(key):
            return sum(int(c[key]) for c in cells)
        output.append(dict(rate=int(rate[1:]) / 100, starts=len(cells), intervals=len(intervals),
                      passed=sum(q['meets_loose'] == 'True' for q in intervals),
                      worst_s=worst if math.isfinite(worst) else None,
                      margin_s=limit-worst if math.isfinite(worst) else None, timely_math=total('timely'),
                      math_offers=total('target_offers'), timely_background=total('timely_background'),
                      background_offers=total('background_offers'),
                      timely_per_s=(total('timely') + total('timely_background')) / sum(float(c['wall_s']) for c in cells)))
    return output


def audit(study, protocol, stage):
    root = Path(study['root'])
    names = read(root / (stage + '-lanes.json'))
    ledger = read(root / 'jobs.json')
    job_ids = {ledger[n]['job'] for n in names}
    usage = accounting(job_ids)
    for delay in (2, 4, 8, 15):
        if usage['complete']:
            break
        time.sleep(delay)
        usage = accounting(job_ids)
    if not usage['complete']:
        write(root / (stage + '-incomplete.json'), dict(stage=stage, allocations=job_states(sorted(job_ids))))
        raise ValueError('An allocation is incomplete. See the stage receipt.')
    out = root / 'stages' / stage
    out.mkdir(parents=True, exist_ok=True)
    data, receipts, hashes = defaultdict(list), {}, {}
    for lane in protocol['lanes']:
        if lane['lane'] not in names:
            continue
        inp = root / lane['lane'] / 'inputs'
        if sha(inp / 'SHA256.json') != lane['input_sha256']:
            raise ValueError('Input manifest changed')
        verify_bundle(inp)
        audit_lane(root, lane, data, receipts, hashes)
        cells = [c for c in data['cells'] if c['lane'] == lane['lane']]
        if any(c['job'] != ledger[lane['lane']]['job'] for c in cells):
            raise ValueError('GPU receipt differs from allocation')
    starts = sum(ledger[n]['starts'] for n in names)
    offers = sum(int(c['target_offers']) + int(c['background_offers']) for c in data['cells'])
    if (len(receipts) != len(names) or len(data['cells']) != starts or len(data['signals']) != starts
            or len(data['timings']) != offers or len(data['targets']) != sum(int(c['target_offers']) for c in data['cells'])):
        raise ValueError('Incomplete request, answer or server records')
    conditions = summarize(data, protocol['deadline_s'])
    next_stage, next_names = advance(stage, data['intervals'])
    for name in ('cells', 'intervals', 'signals'):
        save_csv(out / (name + '.csv'), data[name])
    for name in ('targets', 'timings'):
        write_gzip(out / (name + '.csv.gz'), data[name])
    write(out / 'verification.json', dict(receipts=receipts, raw_sha256=hashes, accounting=usage))
    write(out / 'decision.json', dict(stage=stage, starts=starts, offers=offers, conditions=conditions,
          next_stage=next_stage, next_lanes=next_names, protocol_sha256=sha(root / 'protocol.json')))
    if next_stage:
        submit_stage(study, protocol, next_stage, next_names)
    else:
        publish(study, protocol)


def publish(study, protocol):
    root, dest = Path(study['root']), Path(study['curated_output'])
    ledger = read(root / 'jobs.json')
    stages, visited = [], set()
    stage = 'screen'
    while stage:
        if stage in visited:
            raise ValueError('Cycle in stage decisions')
        visited.add(stage)
        path = root / 'stages' / stage
        d = read(path / 'decision.json')
        if d['protocol_sha256'] != sha(root / 'protocol.json'):
            raise ValueError('Stage used a different registration')
        stages.append(d)
        stage = d['next_stage']
    total = sum(s['starts'] for s in stages)
    if total > protocol['start_limit'] or total != sum(v['starts'] for v in ledger.values() if v['kind'] == 'gpu'):
        raise ValueError('Final allocation ledger disagrees with audit')
    confirmed = any(s['stage'] == 'fresh550' and s['conditions'][0]['passed'] == 48 for s in stages)
    suite = check_suite(root)
    out = root / 'verified-results'
    out.mkdir(exist_ok=True)
    for name in ('cells.csv', 'intervals.csv', 'signals.csv', 'targets.csv.gz', 'timings.csv.gz'):
        rows = [dict(stage=s['stage'], **r) for s in stages for r in read_csv(root / 'stages' / s['stage'] / name)]
        (write_gzip if name.endswith('.gz') else save_csv)(out / name, rows)
    verdict = ('5.50 reference requests/s met the deadline in every registered screening, known and unseen interval.'
               if confirmed else 'The study finished without a confirmed rate under the registered deadline.')
    lines = ['# Burst capacity at lower reference loads', '', verdict, '',
             '| Stage | Peak requests/s | Intervals passed | Worst p95 (s) | Margin (s) | Timely background | Timely correct MATH | Timely deliveries/s |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    for s in stages:
        for c in s['conditions']:
            worst = f"{c['worst_s']:.2f}" if c['worst_s'] is not None else '∞'
            margin = f"{c['margin_s']:+.2f}" if c['margin_s'] is not None else '−∞'
            lines.append(f"| {s['stage']} | {c['rate']:.2f} | {c['passed']}/{c['intervals']} | {worst} | {margin} | "
                         f"{c['timely_background']}/{c['background_offers']} | {c['timely_math']}/{c['math_offers']} | {c['timely_per_s']:.3f} |")
    scope = ' The 5.00 rate was evaluated on previously seen workloads.' if any('500' in s['stage'] for s in stages) else ''
    lines.extend(['', f'The audit covers {total} fresh server starts and {sum(s["offers"] for s in stages):,} measured offers. '
                 f'All {suite} CPU tests passed.{scope} '
                 '[Design](design.md) · [Per-run measurements](cells.csv) · [Interval and queue timings](intervals.csv) · [Decisions](decision.json)'])
    write(out / 'decision.json', dict(confirmed=[5.50] if confirmed else [], starts=total, cpu_tests=suite, stages=stages))
    write(out / 'verification.json', {s['stage']: read(root/'stages'/s['stage']/'verification.json') for s in stages})
    shutil.copyfile(root / 'jobs.json', out / 'jobs.json')
    shutil.copyfile(root / 'cpu-tests.xml', out / 'cpu-tests.xml')
    (out / 'README.md').write_text('\n'.join(lines) + '\n')
    for file in sorted(out.iterdir(), key=lambda f: f.name == 'README.md'):
        staged = dest / (file.name + '.part')
        shutil.copyfile(file, staged)
        staged.replace(dest / file.name)


def main(action, study):
    root = Path(study['root'])
    protocol = read(root / 'protocol.json')
    verify_bundle(root / 'reporting')
    if (read(root / 'input-check.json')['protocol_sha256'] != sha(root / 'protocol.json')
            or sha(root / 'reporting/SHA256.json') != protocol['code_sha256']
            or sha(root / 'source-arrivals.csv.gz') != protocol['schedule_sha256']
            or sha(root / 'design.md') != protocol['design_sha256']
            or sha(root / 'run.sbatch') != protocol['runner_sha256']):
        raise ValueError('Frozen study registration changed')
    if action == 'snapshot':
        snapshot(study)
    elif action == 'start':
        check_suite(root)
        submit_stage(study, protocol, 'screen', SCREEN)
    else:
        check_suite(root)
        audit(study, protocol, action)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'screen', 'known550', 'fresh550', 'repeat500', 'known500',
                                           'rescue500', 'snapshot'))
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    main(args.action, read(args.study))
