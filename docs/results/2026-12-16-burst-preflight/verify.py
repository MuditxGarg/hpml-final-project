"""Recompute arrival features via cumulative minima and test sensitivity to training excerpts."""
from bisect import bisect_right
from collections import defaultdict
import csv
import gzip
import hashlib
from itertools import groupby
import json
import math
from pathlib import Path
from statistics import mean
import sys


HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quantile(v):
    return sorted(v)[(19 * len(v) + 19) // 20 - 1]


def proxies(records, drain):
    """Compute queue work by subtracting the lowest preceding net arrival count."""
    timestamps = sorted(t for t, _ in records)
    lowest = local = float('inf')
    last = None
    counts, peaks = defaultdict(int), defaultdict(int)
    total, reset = defaultdict(list), defaultdict(list)
    for t, group in groupby(sorted(records), key=lambda r: r[0]):
        items = list(group)
        phase = int((t - 45) // 50) + 1
        end = bisect_right(timestamps, t)
        prior = end - len(items) - t * drain
        lowest = min(lowest, prior)
        local = min(local, prior) if phase == last else prior
        last = phase
        counts[phase] += len(items)
        peaks[phase] = max(peaks[phase], end - bisect_right(timestamps, t - 10))
        for _, stream in items:
            if stream == 'background':
                total[phase].append((end - t * drain - lowest) / drain)
                reset[phase].append((end - t * drain - local) / drain)
    return {i: dict(backlog=quantile(total[i]), reset=quantile(reset[i]),
                    peak10=peaks[i] / 10, rate50=counts[i] / 50) for i in total}


def identify(row):
    if 'window' in row:
        return ('transfer' if row['arm'] == 'mixed2048' else row['arm'], int(row['window'][-1]), 5.)
    group = 'original' if row.get('family', 'original') == 'original' else 'transfer'
    excerpt = int(row['excerpt']) if 'excerpt' in row else int(row['lane'].split('-')[1])
    return group, excerpt, int(row['load'][1:]) / 100


def load(report):
    recorded = defaultdict(list)
    schedules = {}
    for name, digest in report['sources'].items():
        path = HERE.parent / name
        assert sha(path) == digest
        if not name.endswith('timing.csv.gz') and not name.endswith('timings.csv.gz'):
            continue
        offers = defaultdict(list)
        latency = defaultdict(list)
        with gzip.open(path, 'rt') as f:
            for r in csv.DictReader(f):
                key = identify(r)
                idx = key, int(r.get('repetition', 1))
                offers[idx].append((float(r['offered_at_s']), r['stream']))
                if r['stream'] == 'background':
                    assert r['status'] == 'completed'
                    latency[idx, int(r['phase'].split('-')[1])].append(float(r['latency_s']))
        for (key, _), rows in offers.items():
            assert schedules.setdefault(key, sorted(rows)) == sorted(rows)
        for ((key, _), interval), values in latency.items():
            recorded[key, interval].append(quantile(values))
    return schedules, recorded


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    data = json.loads((HERE / 'results.json').read_text())
    assert sha(HERE / 'intervals.csv') == data['predictions']
    assert sha(HERE / 'design.md') == data['design']
    assert sha(HERE.parents[2] / 'cluster/burst_preflight.py') == data['code']
    schedules, refs = load(data)
    with (HERE / 'intervals.csv').open() as f:
        output = {(identify_row(r), int(r['phase'])): r for r in csv.DictReader(f)}
    assert output.keys() == refs.keys() and len(output) == 336
    deadline = data['deadline_s']
    for key, offers in schedules.items():
        model = data['folds'][str(key[1])] if key[0] == 'original' else data['model']
        features = proxies(offers, model['drain'])
        for i in range(1, 13):
            row = output[key, i]
            actual = refs[key, i]
            assert math.isclose(mean(actual), float(row['p95']), abs_tol=1e-8)
            assert int(row['failures']) == sum(x > deadline for x in actual)
            assert int(row['repeats']) == len(actual)
            for score, value in dict(reference=key[2], **features[i]).items():
                fit = model['models'][score]
                prediction = fit['intercept'] + fit['slope'] * value
                assert math.isclose(value, float(row[score + '_score']), abs_tol=1e-8)
                assert math.isclose(prediction, float(row[score + '_p95']), abs_tol=1e-8)
                assert int(row[score + '_alert']) == int(prediction > deadline)
    print('Verified all published interval means, five scores and primary alerts.')
    stress = []
    for held_out, fitted in [('none', data['model']), *data['folds'].items()]:
        for key, offers in sorted(schedules.items()):
            if key[0] != 'transfer':
                continue
            features = proxies(offers, fitted['drain'])
            for metric in ('backlog', 'peak10'):
                model = fitted['models'][metric]
                errors, warnings, bad = [], [], []
                for phase in range(1, 13):
                    forecast = model['intercept'] + model['slope'] * features[phase][metric]
                    actual = refs[key, phase]
                    errors.append(abs(forecast - mean(actual)))
                    warnings.append(forecast)
                    bad.append(max(actual) > deadline)
                stress.append(dict(omitted=held_out, drain=fitted['drain'], excerpt=key[1], reference=key[2],
                                   metric=metric, maximum=max(warnings), margin=deadline-max(warnings),
                                   missed=sum(f and p <= deadline for f, p in zip(bad, warnings)),
                                   false_alarms=sum(not f and p > deadline for f, p in zip(bad, warnings)),
                                   unsafe=int(any(bad)), alert=int(max(warnings) > deadline), mae=mean(errors)))
    return stress


def identify_row(r):
    return r['panel'], int(r['excerpt']), float(r['reference'])


if __name__ == '__main__':
    rows = verify()
    with Path(sys.argv[1]).open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
