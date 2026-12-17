"""Replay an optimistic bound from the four measured lane durations, without changing any queue."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
SPLIT = REPORTS / '2026-12-16-budget-routing/inputs/split.json'
DECEMBER = {
    'width': ('controller-width-ablation-20261202T062010Z', '2026-12-02-controller-width-ablation-a6000', 1),
    'absolute': ('controller-absolute-ladder-20261202T134140Z', '2026-12-02-controller-absolute-ladder-a6000', 3),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_certain(keys, times):
    """A pending vote could tie an existing challenger, or replace the first winning lane."""
    for time in sorted(set(times)):
        pending = [i for i, s in enumerate(times) if s > time]
        if not pending:
            return time
        seen = [k if t <= time else 0 for k, t in zip(keys, times)]
        counts = Counter(k for k in seen if k)
        if not counts:
            continue
        key = max(counts, key=counts.get)
        lane = seen.index(key)
        if min(pending) < lane or len(pending) > counts[key]:
            continue
        if all(k == key or count + len(pending) < counts[key] or
               (count + len(pending) == counts[key] and seen.index(k) > lane)
               for k, count in counts.items()):
            return time
    raise ValueError('Missing lane times')


def compact(panel, block, q, r, score=None):
    assert r['n'] == 4 and r['budget'] == 0 and r['transport_completed']
    assert len(r['parts']) == len(r['vote_keys']) == 4
    times = [part['seconds'] for part in r['parts']]
    assert all(p['status'] == 'completed' and p['token_count_complete'] for p in r['parts'])
    assert all(math.isfinite(t) and t > 0 for t in times)
    lag = r.get('dispatch_lag_s', 0.)
    assert lag >= 0 and lag + max(times) <= r['latency_s'] + 1e-7
    keys = [r['vote_keys'].index(k) + 1 if k else 0 for k in r['vote_keys']]
    counts = Counter(k for k in keys if k)
    lane = keys.index(max(counts, key=counts.get)) if counts else None
    assert (r['parts'][lane]['pred'] if lane is not None else None) == r['pred']
    if score is not None:
        assert score['latency_s'] == r['latency_s'] and score['status'] == r['status']
        assert sum(p['completion_tokens'] for p in r['parts']) == score['tokens']
    return dict(panel=panel, block=block, question=q, keys=''.join(map(str, keys)), lag=lag,
                latency=r['latency_s'], correct=int(score['correct']) if score is not None else '',
                **{f's{i}': t for i, t in enumerate(times)})


def data(archives, ids):
    rows, hashes, coverage = [], {}, {}
    for panel, name in [('validation', 'real-answer-validation'), ('loaded', 'real-answer-load')]:
        path = REPORTS / ('2026-11-12-' + name) / 'raw-evidence.zip'
        hashes[str(path.relative_to(REPORTS))] = digest(path)
        count = kept = 0
        with ZipFile(path) as z:
            for n in sorted(z.namelist()):
                if not n.endswith(('N4-B0-scored.jsonl', '/raw.jsonl')):
                    continue
                for line in z.read(n).splitlines():
                    r = json.loads(line)
                    if (r['n'], r['budget']) != (4, 0) or r.get('stream', 'target') != 'target':
                        continue
                    q = r.get('question_id', r['id'])
                    count += 1
                    if q in ids:
                        rows.append(compact(panel, Path(n).parent.name, q, r))
                        kept += 1
        assert count == (5 if panel == 'validation' else 20)
        coverage[panel] = [kept, count]
    for panel, (base, study, nseeds) in DECEMBER.items():
        path = REPORTS / study / 'scored.jsonl'
        hashes[str(path.relative_to(REPORTS))] = digest(path)
        scores = {}
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r['policy'] is None and (r['n'], r['budget']) == (4, 0):
                key = r['seed'], r['question']
                assert key not in scores
                scores[key] = r
        assert len(scores) == 75 * nseeds
        count = kept = 0
        files = sorted((archives / base).glob('attempt-1/runs/seed-*/*-square/cell-*-N4-B0.jsonl'))
        assert len(files) == nseeds, 'Missing archived four-vote cells'
        for raw in files:
            hashes[str(raw.relative_to(archives))] = digest(raw)
            seed = int(raw.parents[1].name.removeprefix('seed-'))
            for line in raw.read_text().splitlines():
                r = json.loads(line)
                if r['stream'] != 'target' or not r['measured']:
                    continue
                count += 1
                q = r['question_id']
                score = scores.pop((seed, q))
                if q in ids:
                    rows.append(compact(panel, str(seed), q, r, score))
                    kept += 1
        assert not scores
        coverage[panel] = [kept, count]
    return rows, hashes, coverage


def summarize(rows, ids):
    seen = set()
    panels = {}
    for row in rows:
        panel = row['panel']
        item = (panel, row['block'], row['question'])
        assert item not in seen and item[2] in ids
        seen.add(item)
        times = [float(row[f's{i}']) for i in range(4)]
        keys = list(map(int, row['keys']))
        assert len(keys) == 4 and all(0 <= k <= 4 for k in keys)
        assert all(math.isfinite(t) and t > 0 for t in times)
        lag, latency = float(row['lag']), float(row['latency'])
        assert math.isfinite(latency) and lag >= 0 and lag + max(times) <= latency + 1e-7
        first = first_certain(keys, times)
        lower = lag + first
        group = panels.setdefault(panel, dict(offers=0, earlier=0, total_s=0., earliest_total_s=0.))
        group['offers'] += 1
        group['earlier'] += int(first < max(times))
        group['total_s'] += latency
        group['earliest_total_s'] += lower
        if panel in DECEMBER:
            path = REPORTS / DECEMBER[panel][1] / 'calibration.json'
            if 'calibration' not in group:
                group['calibration'] = digest(path)
                group['correct'] = 0
                tight, loose = json.loads(path.read_text())['latency_targets_s']
                group['targets'] = [dict(seconds=t, timely=0, upper=0) for t in (tight, loose)]
            correct = int(row['correct'])
            assert correct in (0, 1)
            group['correct'] += correct
            for target in group['targets']:
                target['timely'] += correct * (latency <= target['seconds'])
                target['upper'] += correct * (lower <= target['seconds'])
    for panel, group in panels.items():
        group['questions'] = len({q for p, _, q in seen if p == panel})
        group['saving_upper'] = 1 - group['earliest_total_s'] / group['total_s']
    return panels


def run(archives=None, output=None):
    if not __debug__:
        raise RuntimeError('Run without -O')
    split = json.loads(SPLIT.read_text())
    ids = set(split['fit'] + split['selection'])
    assert len(ids) == 400 and not ids.intersection(split['confirmation'])
    if archives is not None:
        rows, hashes, coverage = data(archives, ids)
        output.mkdir(parents=True, exist_ok=False)
        with (output / 'clocks.csv').open('x', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
    directory = output or HERE
    csv_path = directory / 'clocks.csv'
    with csv_path.open() as f:
        panels = summarize(csv.DictReader(f), ids)
    summary = dict(panels=panels, clocks=digest(csv_path), code=digest(Path(__file__)),
                   design=digest(HERE / 'clocks-design.md'), split=digest(SPLIT))
    if archives is None:
        expected = json.loads((HERE / 'clocks.json').read_text())
        assert all(expected[k] == v for k, v in summary.items())
        coverage = expected['eligible_total']
        for name, digest_value in expected['sources'].items():
            if name.startswith('2026-'):
                assert digest(REPORTS / name) == digest_value
    else:
        summary.update(eligible_total=coverage, sources=hashes)
        (output / 'clocks.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')
    assert set(panels) == set(coverage)
    for name, group in panels.items():
        assert group['offers'] == coverage[name][0]
        print(name, coverage[name], group['earlier'], group['saving_upper'], group.get('targets'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, help='Parent of the two archived December controller runs')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if bool(args.archives) != bool(args.output):
        parser.error('Supply both --archives and --output to extract the original measurements')
    run(args.archives, args.output)
