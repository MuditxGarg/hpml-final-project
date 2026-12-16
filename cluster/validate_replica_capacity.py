"""Act on the independently verified L40S result and test the four reserved arrival windows."""
import argparse
import fcntl
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from burst_interference import frozen, require
from controller_study import read, sha, write
from report_burst_interference import accounting, audit_stage
from report_capacity_confirmation import read_csv
from run_burst_interference import batch, recover, runner, submit

WINDOWS = ('new-1', 'new-2', 'new-3', 'new-4')
PARENT_PROTOCOL = '38b65573c04c73b64ef07830315929fe0ac40d226d01cd2fb1968f229465c6f6'


def decision(stage, expected_intervals):
    """Both latency repeats (or all held-out windows) and both paired MATH bounds must pass."""
    conditions = {c['arm']: c for c in stage['conditions']}
    require(stage['complete'] and len(stage['conditions']) == 2 and set(conditions) == {'mixed2048', 'replicas2'}
            and all(c['intervals'] == expected_intervals and 0 <= c['passed'] <= expected_intervals
                    and c['active_gpu_s'] > 0 for c in conditions.values()), 'Incomplete paired results')
    pair, = stage['quality']
    require((pair['candidate'], pair['reference']) == ('replicas2', 'mixed2048'), 'Wrong quality comparison')
    quality = {m: pair[m]['ci95'][0] for m in ('timely','correct')}
    require(all(isinstance(v, (int, float)) and math.isfinite(v) for v in quality.values()),
            'Missing or invalid lower quality bound')
    dual = conditions['replicas2']
    return dict(passed=dual['passed']==expected_intervals and all(v >= -.05 for v in quality.values()),
                passed_intervals=dual['passed'], required_intervals=expected_intervals,
                lower_paired_quality_bounds=quality, conditions=[
                    dict(arm=c['arm'], timely_correct=c['timely_math'], math_offers=c['math'],
                         active_gpu_hours=c['active_gpu_s']/3600, worst_background_p95_s=c['worst_s'],
                         deliveries_per_active_gpu_hour=c['deliveries_per_gpu_hour'],
                         timely_correct_per_active_gpu_hour=3600*c['timely_math']/c['active_gpu_s']) for c in conditions.values()])


def missed_intervals(path):
    def seconds(value):
        return float(value) if value else None
    return [dict(window=r['window'],repetition=int(r['repetition']),arm=r['arm'],phase=r['phase'],
                 background_p95_s=seconds(r['unconditional_p95_s']),engine_queue_p95_s=seconds(r['engine_queue_p95_s']),
                 dispatch_p95_s=seconds(r['dispatch_p95_s']),failures=int(r['failures']))
            for r in read_csv(path) if r['meets_loose']=='False']


def schedule_gate(study, verifier):
    root = Path(study['root'])
    with (root/'gate.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        receipts = root/'gate-jobs.json'
        jobs = read(receipts) if receipts.exists() else {}
        if verifier not in jobs:
            # A terminated prerequisite may have left Slurm's in-memory job table.
            lines = subprocess.check_output(['sacct','-X','-n','-P','-j',verifier,'-o','JobIDRaw,State%32'],text=True)
            terminal = {'COMPLETED','FAILED','CANCELLED','TIMEOUT','PREEMPTED','NODE_FAIL','OUT_OF_MEMORY','BOOT_FAIL',
                        'DEADLINE','REVOKED'}
            finished = any(r[0] == verifier and r[1].split()[0] in terminal
                           for r in (line.split('|') for line in lines.splitlines()) if len(r)>1 and r[1])
            pending = [] if finished else ['--dependency=afterany:'+verifier]
            jobs[verifier] = batch(root,'holdout-gate',['--partition=edu1,short','--qos=free','--cpus-per-task=2',
                '--mem=6G','--time=00:15:00',*pending,runner(study,'validate_replica_capacity.py','gate',study['cpu_python'])])
            write(receipts,jobs)
        return jobs[verifier]['job']


def prepare(parent_config, root, verifier):
    parent_study = read(parent_config)
    parent, spec = frozen(parent_study)
    require(sha(parent/'protocol.json')==PARENT_PROTOCOL,'Unexpected parent protocol')
    require(all(sha(parent/'inputs'/w/'mixed.json')==spec['windows'][w]['mixed_sha256'] for w in WINDOWS),
            'Held-out trace differs from its registration')
    root = root.resolve()
    root.parent.mkdir(parents=True,exist_ok=True)
    if not root.exists():
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            target = Path(tmp)/'study'
            (target/'logs').mkdir(parents=True)
            (target/'inputs').symlink_to((parent/'inputs').resolve(),target_is_directory=True)
            # Keep the same server/client and checks used by the parent. Add the held-out audit and scheduler.
            shutil.copytree(parent/'code',target/'code',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            for script in ('validate_replica_capacity.py','run_burst_interference.py'):
                shutil.copy2(Path(__file__).parent/script,target/'code'/script)
            code = target/'code'
            write(code/'SHA256.json',{p.name:sha(p) for p in sorted(code.glob('*.py'))})
            groups = {}
            for i, w in enumerate(WINDOWS):
                arms = ['mixed2048','replicas2']
                groups['holdout-'+w] = dict(stage='capacity',window=w,repetition=1,gpus=2,
                                              arms=arms if i%2==0 else arms[::-1])
            design = Path(__file__).resolve().parents[1]/'docs/results/2026-12-12-replica-validation/design.md'
            shutil.copy2(design,target/'design.md')
            write(target/'protocol.json',dict(spec,groups=groups,start_limit=24,parent_protocol_sha256=PARENT_PROTOCOL,
                  design_sha256=sha(design),code_sha256=sha(code/'SHA256.json')))
            write(target/'input-check.json',dict(protocol_sha256=sha(target/'protocol.json')))
            write(target/'study.json',dict(root=str(root),parent=str(parent),parent_output=parent_study['output'],
                  assets=parent_study['assets'],repo=str(Path(__file__).resolve().parents[1]),
                  audit_script='validate_replica_capacity.py',cpu_python=sys.executable,verifier=verifier))
            target.rename(root)
    study = read(root/'study.json')
    require(Path(study['parent'])==parent and study['verifier']==verifier,'Existing study has another parent')
    frozen(study)
    print('Slurm validation gate',schedule_gate(study,verifier),flush=True)


def gate(study):
    root,spec = frozen(study)
    parent = Path(study['parent'])
    published = Path(study['parent_output'])
    independent = published/'independent-verification.json'
    if not independent.exists():
        # The parent can replace a preempted GPU job and attach its verifier to the replacement audit.
        audit = read(parent/'jobs.json')['audit-capacity']['job']
        latest = read(parent/'verification-jobs.json').get(audit,{}).get('job')
        scheduled = read(root/'gate-jobs.json')
        require(latest and latest not in scheduled,'Parent independent verification unavailable; see the parent audit logs')
        schedule_gate(study,latest)
        return
    result = read(parent/'verified-results/decision.json')
    receipt = read(independent)
    require(result['protocol_sha256']==PARENT_PROTOCOL and result['full_followup'] and
            receipt['status']=='verified' and receipt['published_decision_sha256']==sha(parent/'verified-results/decision.json')
            and receipt['measured_offers']==result['measured_offer_count'], 'Original independent verification differs')
    primary, follow = result['stages']
    require(primary['next_stage']=='capacity' and set(follow['groups'])=={'capacity-e4-r1','capacity-e4-r2'},
            'Unexpected parent comparison')
    outcome = decision(follow,24)
    outcome['allocated_gpu_hours'] = follow['allocated_gpu_hours']
    outcome['misses'] = missed_intervals(parent/'stages/capacity/intervals.csv')
    outcome['independent_verification'] = receipt
    write(root/'parent-result.json',outcome)
    # Keep the later publication accessible from the active checkout without editing either checkout's tracked files.
    if not (root/'parent-results').exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            captured = Path(tmp)/'publication'
            shutil.copytree(parent/'verified-results',captured)
            shutil.copy2(independent,captured/independent.name)
            for name in ('design.md','burst-timeline.png','burst-timeline.md','INTERPRETATION.md'):
                if (published/name).is_file():
                    shutil.copy2(published/name,captured/name)
            captured.rename(root/'parent-results')
    if outcome['passed']:
        submit(study,spec,'capacity',WINDOWS)
    print(json.dumps({k:v for k,v in outcome.items() if k!='independent_verification'},indent=2),flush=True)


def finish(study):
    root,spec = frozen(study)
    names = read(root/'capacity-groups.json')
    require(set(names)==set(spec['groups']) and read(root/'parent-result.json')['passed'],'Unexpected validation stage')
    if recover(study,spec,'capacity',names):
        return
    ledger = read(root/'jobs.json')
    stage = audit_stage(study,spec,'capacity',names,ledger)
    outcome = decision(stage,48)
    folder = root/'stages/capacity'
    outcome['by_window'] = [dict(window=r['window'],arm=r['arm'],passed=int(r['passed']),intervals=int(r['intervals']),
                               timely_correct=int(r['timely_math']),offered=int(r['math']),
                               active_gpu_hours=float(r['active_gpu_s'])/3600)
                            for r in read_csv(folder/'cells.csv')]
    earlier = {e['job']:spec['groups'][n]['gpus'] for n in names for e in ledger[n].get('previous_attempts',[])}
    failed_hours = 0
    if earlier:
        rows = accounting({j:dict(job=j) for j in earlier})
        require(set(rows)==set(earlier),'Missing allocation accounting for an earlier attempt')
        failed_hours = sum(int(row['seconds'])*earlier[j]/3600 for j,row in rows.items())
    outcome.update(misses=missed_intervals(folder/'intervals.csv'), earlier_attempt_gpu_hours=failed_hours,
                   allocated_gpu_hours=stage['allocated_gpu_hours']+failed_hours,protocol_sha256=stage['protocol_sha256'])
    write(root/'validation-result.json',outcome)
    print(json.dumps(outcome,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path,help='Parent study for prepare; frozen held-out study for other actions')
    parser.add_argument('action',choices=('prepare','gate','capacity'))
    parser.add_argument('--out',type=Path)
    parser.add_argument('--verifier',help='Original independent-verification Slurm job')
    args=parser.parse_args()
    if args.action=='prepare':
        if not args.out or not (args.verifier or '').isdigit():
            parser.error('prepare needs --out and --verifier JOBID')
        prepare(args.study,args.out,args.verifier)
    elif args.action=='gate':
        gate(read(args.study))
    else:
        finish(read(args.study))
