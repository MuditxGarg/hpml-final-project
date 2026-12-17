"""Replay timestamp sweeps with an independent event counter and area accumulator."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import groupby
import json
from math import isclose
from pathlib import Path


HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / '2026-12-16-whole-gpu'
FIXED = ('1:0', '4:0', '1:2048')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    details = json.loads((HERE / 'ranges.json').read_text())
    paths = json.loads((PARENT / 'analysis.json').read_text())['paths']
    pipeline = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
    assert details['code'] == digest(pipeline / 'deadline_sensitivity.py')
    assert details['imported'] == digest(pipeline / 'whole_gpu.py')
    assert details['design'] == digest(HERE / 'design.md')
    for name, value in details['inputs'].items():
        assert digest(PARENT / name) == value
    records = defaultdict(list)
    for study, files in paths.items():
        for src in files:
            file = str(Path(src).with_name('scored.jsonl'))
            if file in details['scored']:
                path = HERE.parent / file
                assert digest(path) == details['scored'][file]
                records[study].extend(json.loads(line) for line in path.read_text().splitlines())
    cells = read_csv(PARENT / 'cells.csv')
    summary = read_csv(HERE / 'curves.csv')
    assert len(summary) == len(details['spans']) == 12
    for row, detail in zip(summary, details['spans']):
        study, load, arm = (row[k] for k in ('study', 'load', 'arm'))
        assert [study, load, arm] == [detail[k] for k in ('study', 'load', 'arm')]
        loads = ('light', 'contended') if load == 'paired-episodes' else (load,)
        names = [*FIXED, arm]
        low, high = float(row['tight_s']), float(row['loose_s'])
        times = Counter()
        for c in cells:
            if c['study'] == study and c['load'] in loads and c['arm'] in names:
                times[int(c['seed']), c['arm']] += float(c['wall'])
        seeds = sorted({s for s, _ in times})
        assert len(seeds) == 3
        wall = {a: sum(times[s, a] for s in seeds) for a in names}
        events = []
        for r in records[study]:
            a = r.get('policy') or r['chosen']
            if a in names and r['rate'] in loads and r['correct']:
                events.append((r['latency_s'], r['seed'], a))
        events.append((high, -1, 'end'))
        tally, credit = Counter(), Counter()
        start, against = low, 0.
        segments = 0
        for t, same in groupby(sorted(events), key=lambda x: x[0]):
            if t > start:
                segments += 1
                span = min(t, high) - start
                rates = {a: sum(tally[s, a] for s in seeds) / wall[a] for a in names}
                for a in names:
                    credit[a] += span * rates[a]
                delta = rates[arm] - max(rates[f] for f in FIXED)
                against += span * delta
                assert (delta > 0) == any(a <= start < b for a, b in detail['intervals'])
                all_win = all(tally[s, arm] / times[s, arm] >
                              max(tally[s, f] / times[s, f] for f in FIXED) for s in seeds)
                assert all_win == any(a <= start < b for a, b in detail['all_seed_intervals'])
                if study == '4080-constant' and load == 'light' and start <= 36 < t:
                    print('36 seconds, 4080 light', {a: (sum(tally[s, a] for s in seeds), round(rates[a], 6))
                                                   for a in names})
                start = t
            if t >= high:
                break
            for _, seed, a in same:
                tally[seed, a] += 1
        assert segments == detail['segments']
        assert isclose(against / (high-low), float(row['gap_against_envelope']), abs_tol=1e-12)
        for a in names:
            assert isclose(credit[a] / (high-low), detail['mean_rates'][a], abs_tol=1e-12)
    print('Reconstructed every winning interval and integrated rate in all 12 comparisons.')


if __name__ == '__main__':
    verify()
