"""Check the whole-device tables against source counters without importing the estimator."""
from collections import defaultdict
import csv
import hashlib
from itertools import combinations_with_replacement
import json
import math
from pathlib import Path
from statistics import quantiles
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
FIXED = ('1:0', '4:0', '1:2048')
PAIR = 'paired-episodes'
KEYS = dict(jobs='target_jobs', loose='target_correct_loose', tight='target_correct_tight',
            eventual='target_correct', wall='cell_wall_s', attributed='target_gpu_s',
            bg_jobs='background_jobs', bg_loose='background_within_loose', bg_tight='background_within_tight')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(value, expected):
    if not math.isclose(float(value), expected, abs_tol=1e-12, rel_tol=1e-12):
        raise ValueError((value, expected))


def read(filename):
    with (HERE / filename).open() as f:
        return list(csv.DictReader(f))


def evidence(meta):
    records = {}
    for study, sources in meta['paths'].items():
        for source in sources:
            path = HERE.parent / source
            assert sha(path) == meta['sources'][source]
            if path.suffix == '.zip':
                with ZipFile(path) as z:
                    rows = [(item['scored'], 'square', item['arm'].strip('()').replace(',', ':'))
                            for item in json.loads(z.read('cells.json'))]
            else:
                rows = [(r, r['rate'], r.get('policy') or f"{r['n']}:{r['budget']}")
                        for r in json.loads(path.read_text())['cells']]
            for row, load, arm in rows:
                if row['target_jobs']:
                    key = study, load, str(row['seed']), arm
                    assert key not in records
                    records[key] = row
    return records


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    meta = json.loads((HERE / 'analysis.json').read_text())
    assert sha(HERE / 'design.md') == meta['design']
    assert sha(HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline/whole_gpu.py') == meta['code']
    raw = evidence(meta)
    blocks = defaultdict(lambda: defaultdict(list))
    for row in read('cells.csv'):
        study, load, seed, arm = (row[k] for k in ('study', 'load', 'seed', 'arm'))
        source = raw.pop((study, load, seed, arm))
        for key, field in KEYS.items():
            check(row[key], source[field])
        blocks[study, load][seed, arm].append(source)
    assert not raw
    assert len(blocks) and sum(len({s for s, _ in b}) for b in blocks.values()) == 71
    for study, obj in meta['episode_mixtures'].items():
        left, right = blocks[study, 'light'], blocks[study, 'contended']
        for key in left.keys() & right.keys():
            blocks[study, PAIR][key] = left[key] + right[key]
        assert set(obj['seeds']) == {int(s) for s, _ in blocks[study, PAIR]}
    totals = read('totals.csv')
    pending = {(study, load, a) for (study, load), b in blocks.items() for _, a in b}
    for row in totals:
        study, load, arm = (row[k] for k in ('study', 'load', 'arm'))
        pending.remove((study, load, arm))
        rows = [c for (_, a), cells in blocks[study, load].items() if a == arm for c in cells]
        check(row['cells'], len(rows))
        for key, field in KEYS.items():
            check(row[key], math.fsum(c[field] for c in rows))
        for metric, num, den in [('whole', 'loose', 'wall'), ('tight_rate', 'tight', 'wall'),
                                 ('attributed_rate', 'loose', 'attributed'), ('timely_accuracy', 'loose', 'jobs'),
                                 ('bg_loose_share', 'bg_loose', 'bg_jobs'), ('bg_tight_share', 'bg_tight', 'bg_jobs')]:
            check(row[metric], float(row[num]) / float(row[den]))
    assert not pending
    comparisons = read('comparisons.csv')
    for row in comparisons:
        b = blocks[row['study'], row['load']]
        seeds = sorted({s for s, _ in b})
        n = len(seeds)
        check(row['seeds'], n)

        def rate(arm, draw):
            cells = [c for s in draw for c in b[s, arm]]
            return sum(c['target_correct_loose'] for c in cells) / math.fsum(c['cell_wall_s'] for c in cells)

        def delta(draw):
            return rate(row['arm'], draw) - max(rate(a, draw) for a in FIXED)

        assert row['fixed'] == max(FIXED, key=lambda a: rate(a, seeds))
        check(row['delta'], delta(seeds))
        check(row['seed_wins'], sum(delta([s]) > 0 for s in seeds))
        if n == 1:
            assert not any(row[k] for k in ('boot_low', 'sign_p', 'holm_p', 'omit_low'))
            continue
        draws = []
        for sample in combinations_with_replacement(seeds, n):
            times = math.factorial(n) // math.prod(math.factorial(sample.count(s)) for s in seeds)
            draws.extend([delta(sample)] * times)
        assert len(draws) == n ** n
        cuts = quantiles(draws, n=40, method='inclusive')
        check(row['boot_low'], cuts[0])
        check(row['boot_high'], cuts[-1])
    hist = blocks['A100-cross', PAIR]
    test = blocks['A100-v3', PAIR]

    def historical_rate(arm, i):
        work = [rows[i] for (_, a), rows in hist.items() if a == arm]
        return sum(c['target_correct_loose'] for c in work) / sum(c['cell_wall_s'] for c in work)

    selected = [max(FIXED, key=lambda a: historical_rate(a, i)) for i in range(2)]
    lookup = meta['episode_mixtures']['A100-v3']['earlier_A100']
    assert selected == ['4:0', '1:0']
    combined = []
    for s in sorted({seed for seed, _ in test}):
        picked = [test[s, arm][i] for i, arm in enumerate(selected)]
        assert lookup['choices'][s] == selected
        combined.extend(picked)
        cases = [picked, test[s, 'kv-switch']]
        rates = [sum(c['target_correct_loose'] for c in cells) / sum(c['cell_wall_s'] for c in cells)
                 for cells in cases]
        check(lookup['seed_rates'][s], rates[0])
        print(s, 'lookup and switch', *[f'{v:.6f}' for v in rates])
    for key, field in KEYS.items():
        check(lookup[key], math.fsum(c[field] for c in combined))
    print('Verified', len(read('cells.csv')), 'cells and', len(comparisons), 'contrasts')


if __name__ == '__main__':
    verify()
