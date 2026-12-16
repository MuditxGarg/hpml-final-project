"""Analyze the first minute of contention in the archived five-seed A100 run on CPU."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from zipfile import ZipFile

from analyze_archived_a100_switching import analyze, encode, require

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT/'docs/results'
ARCHIVE = RESULTS/'2026-12-02-a100-switching-load/evidence.zip'
PLAN = RESULTS/'2026-11-16-representative-cohort-4080/cohort/plan.json'
GOLD = RESULTS/'2026-11-30-varying-load-a6000/run/gold.json'
SWITCH, DIRECT = 'kv-switch', '(1,0)'


def sha(path):
    with path.open('rb') as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read_rows(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt') as stream:
        for line in stream:
            yield json.loads(line)


def offer_schedule(config, questions):
    # The recorded harness evenly spaced the offers and shuffled the questions once per seed.
    _, light, contended = config['schedules']['square']
    start, change, end = light['start_s'], contended['start_s'], contended['end_s']
    target_rate = config['arguments']['target_fraction'] * contended['rate_rps']
    require(len(questions) == len(set(questions)) and
            math.isclose(len(questions)/target_rate, end-start), 'Target count differs from archived schedule')
    schedule = {}
    for seed in config['arguments']['seeds']:
        ids = list(questions)
        random.Random(f'{seed}:targets').shuffle(ids)
        for i, q in enumerate(ids):
            t = start + (i+.5)*(end-start)/len(ids)
            period = 'light' if t < change else 'first_60s' if t < change+60 else 'rest_of_contention'
            schedule[seed, q] = (t, period)
    return schedule


def signal_counts(samples, times, threshold, max_age):
    """Two alignments of the integer-binned sampler clock with scheduled offers."""
    seconds = [s for s, _ in samples]
    means = []
    for i, (s, _) in enumerate(samples):
        values = [v for t,v in samples[max(0, i-60):i+1] if t >= s-60]
        means.append(sum(values)/len(values))
    counts = {}
    for label, back in [('previous_bin',1), ('including_offer_bin',0)]:
        eligible = 0
        for t in times:
            i = bisect_right(seconds, math.floor(t)-back)-1
            if i >= 0 and t-seconds[i] <= max_age and means[i] < threshold:
                eligible += 1
        counts[label] = eligible
    return counts


def telemetry(config, cells, archived, schedule):
    rule, = [p for p in config['policies'] if p['name']==SWITCH]
    change = config['schedules']['square'][-1]['start_s']
    result = {}
    for c in cells:
        if c['arm'] != SWITCH:
            continue
        seed = c['scored']['seed']
        first = archived['seconds_from_transition_to_threshold'][seed][SWITCH]['mean_60s']
        by_period = {}
        for period in ('first_60s','rest_of_contention'):
            times = [t for (s,_),(t,p) in schedule.items() if s==seed and p==period]
            by_period[period] = dict(offered=len(times), below_threshold_at_offer=signal_counts(
                c['kv_samples'], times, rule['rules'][0]['kv_mean_below'], rule.get('max_signal_age_s',5)))
        result[seed] = dict(first_mean_crossing_s=first,
            offers_before_first_mean_crossing=sum(change<=t<change+first for (s,_),(t,_) in schedule.items() if s==seed)
            if first is not None else None, periods=by_period)
    counts = Counter(p for _,p in schedule.values())
    # Bounds from the published contended-phase marginals, without assigning grades to timestamps.
    bounds = {}
    for arm in (SWITCH,DIRECT):
        phase = archived['by_phase'][arm]['contended']
        require(phase['offers']==counts['first_60s']+counts['rest_of_contention'], 'Different phase population')
        late = phase['eventual_correct']-phase['timely_correct']
        bounds[arm] = dict(contended_correct_but_late=late, possible_in_first_60s=[
            max(0,late-counts['rest_of_contention']),min(counts['first_60s'],late)])
    below = {p:{mode:sum(r['periods'][p]['below_threshold_at_offer'][mode] for r in result.values())
                for mode in ('previous_bin','including_offer_bin')} for p in ('first_60s','rest_of_contention')}
    return dict(by_seed=result, offered_per_arm=dict(counts), below_threshold_at_offer=below,
                bounds_from_phase_totals=bounds)


def raw_rows(run, cells, hashes, verifier=None):
    # Use the same symbolic grader and 150-question gold as the matched study.
    if verifier is None:
        import math_verify  # noqa: F401  the historical scorer requires the symbolic grader
        sys.path.insert(0, str(ROOT/'tcr_pipeline_full/tcr_pipeline'))
        from answer_scoring import is_correct
        verifier = is_correct
    gold = json.loads(GOLD.read_text())
    hashes['gold.json'] = sha(GOLD)
    for c in cells:
        if c['arm'] not in (SWITCH,DIRECT):
            continue
        _, block, cell = c['name'].split('/')
        path = run/block/(cell+'.jsonl')
        if not path.is_file():
            path = path.with_suffix('.jsonl.gz')
        hashes[str(path.relative_to(run))] = sha(path)
        for r in read_rows(path):
            if r['stream'] != 'target' or not r['measured']:
                continue
            correct = r['status']=='completed' and r.get('pred') is not None and verifier(gold[r['question_id']],r['pred'])
            yield dict(rate='square', seed=c['scored']['seed'], question=r['question_id'], phase_rate=r['phase_rate'],
                       policy=SWITCH if c['arm']==SWITCH else None, n=1, budget=0, at_s=r['at_s'],
                       status=r['status'], chosen=f"{r['n']}:{r['budget']}" if 'n' in r else None,
                       correct=int(bool(correct)), latency_s=r.get('latency_s'))


def paired_requests(rows, schedule, deadline, archived, *, verified_traces=False):
    """Pair offers by seed and question, and reconcile the actual grades before reporting time bins."""
    paired = defaultdict(dict)
    last_offer = {}
    for r in rows:
        arm = r['policy'] or f"({r['n']},{r['budget']})"
        if arm not in (SWITCH,DIRECT):
            continue
        key = (r['seed'], r['question'])
        require(key in schedule and arm not in paired[key] and r['rate']=='square', 'Duplicate or unexpected offer')
        t, period = schedule[key]
        require(r['phase_rate']==('light' if period=='light' else 'contended') and
                math.isclose(r.get('at_s',t),t,rel_tol=0,abs_tol=1e-6), 'Offer disagrees with archived schedule')
        if not verified_traces and 'at_s' not in r:
            # The original scorer emitted each cell's targets in trace order. This cross-checks
            # within-phase offer positions when the scored file is the only surviving input.
            seq = (r['seed'],arm)
            require(t > last_offer.get(seq,-1), 'Question order differs from the original scorer')
            last_offer[seq] = t
        latency = r['latency_s']
        correct = r['correct']
        require(r['status'] in ('completed','no_answer','drop','error','timeout','censored') and
                correct in (0,1) and (not correct or r['status']=='completed') and
                (r['status'] not in ('completed','no_answer') or
                 (isinstance(latency,(float,int)) and math.isfinite(latency) and latency>=0)),
                'Inconsistent target grade or latency')
        timely = int(bool(correct) and latency<=deadline)
        require(r.get('correct_loose',timely)==timely, 'Deadline grade differs from latency')
        allowed = (None,'1:0','1:2048') if arm==SWITCH else (None,'1:0')
        require(r['chosen'] in allowed, 'Unexpected recorded action')
        paired[key][arm] = (timely, correct-timely, r['chosen'])
    require(paired.keys()==schedule.keys() and all(set(p)=={SWITCH,DIRECT} for p in paired.values()),
            'Missing matched question, seed or arm')
    by_seed = defaultdict(Counter)
    periods = defaultdict(Counter)
    for key, arms in paired.items():
        period = schedule[key][1]
        tally = periods[period]
        tally['offered_pairs'] += 1
        for arm, (timely,late,choice) in arms.items():
            totals = by_seed[key[0],arm]
            totals['timely'] += timely
            totals['correct'] += timely+late
            prefix = 'switch' if arm==SWITCH else 'direct'
            tally[prefix+'_timely_correct'] += timely
            tally[prefix+'_correct_but_late'] += late
        sw, direct = arms[SWITCH], arms[DIRECT]
        tally['switch_only_timely'] += sw[0] and not direct[0]
        tally['direct_only_timely'] += direct[0] and not sw[0]
        tally['switch_only_correct_but_late'] += sw[1] and not direct[1]
        tally['direct_only_correct_but_late'] += direct[1] and not sw[1]
        for label, action in [('deep','1:2048'),('direct','1:0'),('unknown',None)]:
            assigned = sw[2] == action
            tally['switch_'+label+'_offers'] += assigned
            tally['switch_'+label+'_correct_but_late'] += assigned and sw[1]
            tally['direct_only_timely_when_switch_'+label] += assigned and direct[0] and not sw[0]
    for (seed,arm), total in by_seed.items():
        known = archived['by_seed'][seed][arm]
        require((total['timely'],total['correct'])==(known['timely_correct'],known['eventual_correct']),
                f'Seed grades differ from archive for {seed} {arm}')
    for arm,prefix in [(SWITCH,'switch'),(DIRECT,'direct')]:
        for phase,window in [('light',['light']),('contended',['first_60s','rest_of_contention'])]:
            known = archived['by_phase'][arm][phase]
            timely = sum(periods[p][prefix+'_timely_correct'] for p in window)
            late = sum(periods[p][prefix+'_correct_but_late'] for p in window)
            require((timely,timely+late)==(known['timely_correct'],known['eventual_correct']),
                    'Phase grades differ from archive')
    for tally in periods.values():
        n = tally['offered_pairs']
        tally['paired_timely_accuracy_difference'] = (tally['switch_only_timely']-tally['direct_only_timely'])/n
        tally['paired_late_correct_rate_difference'] = (tally['switch_correct_but_late']-tally['direct_correct_but_late'])/n
    return dict(periods)


def check_run_files(run, config, schedule, hashes):
    manifest = run/'manifest.json'
    if manifest.is_file():
        m = json.loads(manifest.read_text())
        hw = m['hardware_user_supplied']
        require(m['status']=='complete' and set(m['completed'])==set(config['blocks_scored'])
                and m['environment']['git_commit']==config['git_commit']
                and all(hw[k]==config['hardware'][k] for k in ('gpu_model','model_revision','kv_cache_tokens')),
                'Manifest differs from the published A100 run')
        hashes[manifest.name] = sha(manifest)
    verified = 0
    for seed in config['arguments']['seeds']:
        path = run/f'seed-{seed}-square/trace.json'
        if not path.is_file():
            continue
        targets = [e for e in json.loads(path.read_text())['events'] if e['stream']=='target' and e['measured']]
        expected = {q:t for (s,q),(t,_) in schedule.items() if s==seed}
        require(len(targets)==len(expected) and {e['question_id'] for e in targets}==set(expected)
                and all(math.isclose(e['at_s'],expected[e['question_id']],rel_tol=0,abs_tol=1e-6) for e in targets),
                'Original trace differs from reconstructed target times')
        hashes[str(path.relative_to(run))] = sha(path)
        verified += 1
    return verified == len(config['arguments']['seeds'])


def report(archive, requests=None):
    archived = analyze(archive)
    with ZipFile(archive) as z:
        config = json.loads(z.read('source.json'))['config']
        cells = json.loads(z.read('cells.json'))
    plan = requests/'plan.json' if requests and requests.is_dir() and (requests/'plan.json').is_file() else PLAN
    questions = [q['id'] for q in json.loads(plan.read_text())['questions']]
    schedule = offer_schedule(config, questions)
    result = dict(source_run=archived['summary_run'], evidence_sha256=sha(archive), plan_sha256=sha(plan),
                  transition_s=config['schedules']['square'][-1]['start_s'], window_s=60,
                  telemetry=telemetry(config,cells,archived,schedule))
    if requests is not None:
        path = requests/'scored.jsonl' if requests.is_dir() else requests
        if requests.is_dir() and not path.is_file() and (requests/'scored.jsonl.gz').is_file():
            path = requests/'scored.jsonl.gz'
        hashes = {}
        verified_traces = requests.is_dir() and check_run_files(requests, config, schedule, hashes)
        if requests.is_dir() and not path.is_file():
            rows = raw_rows(requests,cells,hashes)
        else:
            hashes[path.name] = sha(path)
            rows = read_rows(path)
        result['observed_pairs'] = paired_requests(rows,schedule,archived['latency_targets_s']['loose'],archived,
                                                  verified_traces=verified_traces)
        result['request_sources_sha256'] = hashes
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,default=ARCHIVE)
    parser.add_argument('--requests',type=Path,help='Original scored.jsonl[.gz] or the matched run directory')
    parser.add_argument('--output',type=Path)
    args = parser.parse_args()
    data = encode(report(args.archive,args.requests))
    if args.output:
        args.output.write_bytes(data)
    else:
        sys.stdout.buffer.write(data)
