"""Estimate L40S interval risk from published, planned arrival clocks alone."""
import argparse
from collections import defaultdict, deque
import csv
import gzip
import hashlib
from itertools import groupby
import json
import math
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[1] / 'docs/results'
STUDY = ROOT / '2026-12-16-burst-preflight'
FILES = {
    '2026-12-05-long-burst-capacity': 'request-timing.csv.gz',
    '2026-12-06-lower-burst-capacity': 'request-timing.csv.gz',
    '2026-12-07-burst-margin': 'timings.csv.gz',
    '2026-12-09-burst-interference/primary': 'timings.csv.gz',
}
DEADLINE = 24.74587801564485
DRAINS = tuple(x / 4 for x in range(12, 41))
MODELS = ('backlog', 'reset', 'peak10', 'rate50', 'reference')
PHASES = tuple(range(1, 13))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def p95(xs):
    if not xs:
        raise ValueError('Empty interval')
    return sorted(xs)[math.ceil(.95 * len(xs)) - 1]


def run_key(row):
    return row.get('lane', row.get('group')), row.get('load'), row['arm']


def cohort(row):
    """Only previously published single-device windows are admissible."""
    if 'window' in row:
        if row['window'] not in ('old-3', 'old-4') or row['arm'] not in ('mixed2048', 'background', 'mixed1536'):
            raise ValueError('Outside published interference study')
        group = 'transfer' if row['arm'] == 'mixed2048' else row['arm']
        return group, int(row['window'][-1]), 5.
    if row['arm'] != 'immediate' or row['share'] != '10' or row.get('family') not in (None, 'original', 'fresh', 'old'):
        raise ValueError('Outside published single-device studies')
    group = 'original' if row.get('family') in (None, 'original') else 'transfer'
    return group, int(row.get('excerpt', row['lane'][-1])), int(row['load'][1:]) / 100


def source_clocks(ledger):
    """The experiment holds request IDs fixed and changes their source arrival rows."""
    locations, clocks = defaultdict(set), defaultdict(dict)
    for row in ledger:
        panel = {'original': 'original', 'fresh': 'transfer'}[row['family']]
        excerpt = int(row['excerpt'])
        source = int(row['source_row'])
        locations[panel, excerpt].add(source)
        event = f'burst-{source:07d}' if panel == 'original' else row['event']
        if event:
            if event in clocks[panel, excerpt]:
                raise ValueError('Repeated event in arrival ledger')
            clocks[panel, excerpt][event] = float(row['offer_s']), row['phase']
    if sum(map(len, locations.values())) != len(set().union(*locations.values())):
        raise ValueError('Overlapping source arrival windows')
    return clocks, locations


def load_runs():
    sources, schedules = {}, {}
    outcomes = defaultdict(list)
    cells = offers = 0
    name = '2026-12-06-lower-burst-capacity/source-arrivals.csv.gz'
    sources[name] = digest(ROOT / name)
    with gzip.open(ROOT / name, 'rt') as f:
        clocks, locations = source_clocks(csv.DictReader(f))
    if len(locations) != 8 or {len(v) for v in locations.values()} != {4096}:
        raise ValueError('Incomplete source arrival ledger')
    for folder, filename in FILES.items():
        path = ROOT / folder
        for file in (filename, 'intervals.csv'):
            sources[folder + '/' + file] = digest(path / file)
        measurements = defaultdict(list)
        with gzip.open(path / filename, 'rt') as stream:
            for row in csv.DictReader(stream):
                measurements[run_key(row)].append(row)
        reported = {}
        with (path / 'intervals.csv').open() as stream:
            for r in csv.DictReader(stream):
                key = run_key(r), r['phase']
                if key in reported:
                    raise ValueError('Duplicate interval')
                reported[key] = r
        for run, rows in measurements.items():
            cells += 1
            offers += len(rows)
            status = defaultdict(list)
            schedule = []
            group = cohort(rows[0])
            family = 'original' if group[0] == 'original' else 'transfer'
            for r in rows:
                when = float(r['offered_at_s'])
                if clocks[family, group[1]][r['event']] != (when, r['phase']):
                    raise ValueError('Scheduled offer differs from source arrival ledger')
                i = int((when - 45) // 50) + 1
                if (r['phase'] != f'interval-{i}' or i not in PHASES or cohort(r) != group or
                        r['stream'] not in ('target', 'background')):
                    raise ValueError('Broken workload or interval assignment')
                schedule.append((when, r['event'], r['stream'], i))
                if r['stream'] == 'background':
                    latency = float(r['finished_at_s']) - when if r['status'] == 'completed' else math.inf
                    status[i].append(latency)
            schedule.sort()
            if len({s[1] for s in schedule}) != len(schedule) or schedules.setdefault(group, schedule) != schedule:
                raise ValueError('Different or duplicate offers in repeats')
            for phase in PHASES:
                record = reported.pop((run, f'interval-{phase}'))
                value = p95(status[phase])
                if (len(status[phase]) != int(record['jobs']) or not math.isfinite(value) or
                        not math.isclose(value, float(record['unconditional_p95_s']), abs_tol=1e-7) or
                        (value <= DEADLINE) != (record['meets_loose'] == 'True')):
                    raise ValueError('Interval outcome disagrees with source')
                outcomes[group, phase].append(value)
        if reported:
            raise ValueError('Extra reported interval')
    if (cells, len(schedules), len(outcomes)) != (52, 28, 336):
        raise ValueError('Missing study cells')
    return schedules, outcomes, dict(sources=sources, cells=cells, offers=offers, intervals=12*cells)


def arrival_scores(schedule, drain):
    """Only (offer time, event ID, stream, interval) are available to the score calculation."""
    if drain <= 0:
        raise ValueError('Nonpositive service rate')
    trailing = deque()
    out = defaultdict(lambda: dict(backlog=[], reset=[], rate50=0, peak10=0))
    clock, last = 0., None
    work = cleared = 0.
    for when, batch in groupby(schedule, key=lambda x: x[0]):
        arrivals = list(batch)
        phase = arrivals[0][3]
        if when < clock or any(r[3] != phase for r in arrivals):
            raise ValueError('Invalid clock or tied phase')
        busy = len(arrivals)
        background = sum(r[2] == 'background' for r in arrivals)
        drained = (when - clock) * drain
        work = max(0., work - drained) + busy
        cleared = (0. if phase != last else max(0., cleared - drained)) + busy
        while trailing and trailing[0] <= when - 10:
            trailing.popleft()
        trailing.extend([when] * busy)
        info = out[phase]
        info['peak10'] = max(info['peak10'], len(trailing))
        info['rate50'] += busy
        info['backlog'].extend([work / drain] * background)
        info['reset'].extend([cleared / drain] * background)
        clock, last = when, phase
    return {i: dict(peak10=v['peak10'] / 10, rate50=v['rate50'] / 50,
                    backlog=p95(v['backlog']), reset=p95(v['reset'])) for i, v in out.items()}


def prepare(schedules, outcomes):
    rows = []
    for schedule, events in sorted(schedules.items()):
        group, excerpt, reference = schedule
        proxies = {d: arrival_scores(events, d) for d in DRAINS}
        for phase in PHASES:
            values = outcomes[schedule, phase]
            rows.append(dict(panel=group, excerpt=excerpt, reference=reference, phase=phase,
                             repeats=len(values), p95=mean(values), max_p95=max(values), min_p95=min(values),
                             failed=int(max(values) > DEADLINE), failures=sum(x > DEADLINE for x in values),
                             scores={d: dict(reference=reference, **m[phase]) for d, m in proxies.items()}))
    return rows


def fit(rows, metric, drain):
    scores = [r['scores'][drain][metric] for r in rows]
    y = [r['p95'] for r in rows]
    x0, y0 = mean(scores), mean(y)
    sxx = math.fsum((x - x0)**2 for x in scores)
    sxy = math.fsum((x - x0)*(v - y0) for x, v in zip(scores, y))
    slope = max(0., sxy / sxx) if sxx > 0 else 0.
    failures = [x for r, x in zip(rows, scores) if r['failed']]
    if not failures:
        raise ValueError('Training sample has no failures for conservative calibration')
    return dict(intercept=y0-slope*x0, slope=slope, conservative=min(failures))


def choose_drain(rows):
    errors = {}
    for d in DRAINS:
        residuals = []
        for k in sorted({r['excerpt'] for r in rows}):
            fit_rows = [r for r in rows if r['excerpt'] != k]
            model = fit(fit_rows, 'backlog', d)
            residuals.extend(abs(r['p95'] - model['intercept'] - model['slope']*r['scores'][d]['backlog'])
                             for r in rows if r['excerpt'] == k)
        errors[d] = mean(residuals)
    return min(DRAINS, key=errors.get), errors


def calibrate(rows):
    if any(r['panel'] != 'original' for r in rows):
        raise ValueError('Training must be restricted to original schedules')
    d, errors = choose_drain(rows)
    return dict(drain=d, train_excerpts=sorted({r['excerpt'] for r in rows}), validation_mae=errors,
                models={metric: fit(rows, metric, d) for metric in MODELS})


def predict(r, fitted):
    if r['panel'] == 'original' and r['excerpt'] in fitted['train_excerpts']:
        raise ValueError('Calibration leakage')
    d = fitted['drain']
    row = {k: v for k, v in r.items() if k != 'scores'}
    row['drain'] = d
    for key, model in fitted['models'].items():
        value = r['scores'][d][key]
        predicted = model['intercept'] + model['slope'] * value
        row[key + '_score'] = value
        row[key + '_p95'] = predicted
        row[key + '_alert'] = int(predicted > DEADLINE)
        row[key + '_conservative'] = int(value >= model['conservative'])
    return row


def alerts(rows, key):
    def counts(pairs):
        return {name: sum((a, b) == (y, prediction) for a, b in pairs)
                for name, y, prediction in [('tp', 1, 1), ('fn', 1, 0), ('fp', 0, 1), ('tn', 0, 0)]}
    schedules = defaultdict(list)
    for r in rows:
        schedules[r['excerpt'], r['reference']].append(r)
    runs = [(max(r['failed'] for r in run), max(r[key] for r in run)) for run in schedules.values()]
    return dict(intervals=counts([(r['failed'], r[key]) for r in rows]), schedules=counts(runs))


def summarize(rows):
    estimates = {}
    for metric in MODELS:
        residual = [r['p95'] - r[metric + '_p95'] for r in rows]
        estimates[metric] = dict(mae=mean(map(abs, residual)), worst_underprediction=max(residual),
                                 primary=alerts(rows, metric + '_alert'),
                                 conservative=alerts(rows, metric + '_conservative'))
    return dict(intervals=len(rows), failed=sum(r['failed'] for r in rows),
                inconsistent=sum(0 < r['failures'] < r['repeats'] for r in rows), models=estimates)


def run(output):
    if output.exists():
        raise FileExistsError(output)
    schedules, measured, meta = load_runs()
    rows = prepare(schedules, measured)
    train = [r for r in rows if r['panel'] == 'original']
    fits = {k: calibrate([r for r in train if r['excerpt'] != k]) for k in range(1, 5)}
    model = calibrate(train)
    predictions = [predict(r, fits[r['excerpt']] if r['panel'] == 'original' else model) for r in rows]
    reports = {p: summarize([r for r in predictions if r['panel'] == p])
               for p in ('original', 'transfer', 'mixed1536', 'background')}
    sample = reports['transfer']['models']
    for k in ('primary', 'conservative'):
        check = sample['backlog'][k]['schedules']
        candidate = check['fn'] == 0 and check['tn'] > 0 and sample['backlog']['mae'] < sample['peak10']['mae']
        sample['backlog'][k]['qualifies'] = candidate
    output.mkdir(parents=True, exist_ok=False)
    dest = output / 'intervals.csv'
    with dest.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(predictions[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(predictions)
    result = dict(**meta, model=model, folds=fits, reports=reports, deadline_s=DEADLINE,
                  code=digest(Path(__file__)), design=digest(STUDY / 'design.md'), predictions=digest(dest))
    (output / 'results.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print('Selected service rate', model['drain'])
    for name, summary in sample.items():
        print(name, round(summary['mae'], 3), summary['primary'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
