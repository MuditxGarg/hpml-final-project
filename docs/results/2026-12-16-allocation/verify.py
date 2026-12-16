"""Reconstruct allocation point estimates from pre-merge labels and original serving responses."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path


HERE = Path(__file__).resolve().parent
PIPELINE = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
PRIOR = HERE.parent / '2026-12-16-budget-routing'
MODES = ('proficiency', 'benefit', 'length')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(x, y):
    if not math.isclose(x, y, rel_tol=1e-10, abs_tol=1e-10):
        raise ValueError((x, y))


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def labels(folder, ids):
    return {r['id']: r for path in sorted((PIPELINE / 'tcr_results/main' / folder).glob('chunk_*.json'))
            for r in json.loads(path.read_text()) if r['id'] in ids}


def check_replays(report, choices):
    selected = {q for q, r in choices.items() if r['external_proficiency']}
    assert len(selected) == report['external']['questions'] == 119
    for mode in MODES:
        assert {q for q, r in choices.items() if r['external_' + mode]} == selected
        counts = sum(choices[q]['external_' + mode] == '0' for q in selected)
        assert counts == report['external']['direct'][mode]
    seen = set()
    for name, digest in report['sources']['replays'].items():
        path = HERE.parent / name
        assert sha(path) == digest
        gpu = '4080' if '4080' in name else 'A6000'
        stats = defaultdict(lambda: defaultdict(Counter))
        requests = set()
        for line in path.read_text().splitlines():
            r = json.loads(line)
            q, b = r['question'], r['budget']
            if q not in selected or r.get('policy') or r['n'] != 1 or b not in (0, 2048):
                continue
            workload = gpu + '-' + r['rate']
            key = workload, q, r['seed'], b
            assert key not in requests
            requests.add(key)
            for mode in ('full', 'direct', *MODES):
                action = 2048 if mode == 'full' else 0 if mode == 'direct' else int(choices[q]['external_' + mode])
                if b == action:
                    stats[workload][mode].update(n=1, hits=r['correct'], timely=r['correct_loose'], tokens=r['tokens'])
        for workload, modes in stats.items():
            seen.add(workload)
            for mode, c in modes.items():
                assert c['n'] == 3 * len(selected)
                row = report['external']['replay'][workload][mode]
                close(c['hits'] / c['n'], row['accuracy'])
                close(c['tokens'] / c['n'], row['mean_tokens'])
                close(c['timely'] / c['n'], row['timely'])
                close(1 - c['tokens'] / modes['full']['tokens'], row['saved']['value'])
    assert seen == set(report['external']['replay'])


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    report = json.loads((HERE / 'results.json').read_text())
    sources = report['sources']
    assert sha(HERE / 'design.md') == sources['design']
    assert sha(PIPELINE / 'allocation_controls.py') == sources['code']
    assert sha(PIPELINE / 'budget_routing.py') == sources['imported']
    assert sha(HERE / 'choices.csv') == report['choices']
    assert sha(PRIOR / 'inputs/split.json') == sources['split']
    assert sha(PRIOR / 'routes.csv') == sources['previous']
    split = json.loads((PRIOR / 'inputs/split.json').read_text())
    ids = split['fit'] + split['selection']
    routes = read_csv(HERE / 'choices.csv')
    assert [row['question'] for row in routes] == ids
    assert len(set(ids)) == len(ids) == 400 and not set(ids).intersection(split['confirmation'])
    assert Counter(r['fold'] for r in routes) == {str(i): 80 for i in range(5)}
    choices = {row['question']: row for row in routes}
    earlier = {row['question']: int(row['efficiency']) for row in read_csv(PRIOR / 'routes.csv')}
    direct = labels('rollouts_nothink_cap', set(ids))
    original = labels('rollouts', set(ids))
    assert direct.keys() == original.keys() == set(ids)

    def outcome(q, lane, b):
        if not b:
            a = direct[q]['samples'][lane]
            return int(a['fin'] and a['ft'] <= 2048 and a['ok']), min(a['ft'], 2048)
        trace = original[q]['traces'][lane]
        answer = trace['b'][str(b)]
        return int(answer['ok']), min(trace['L'], b) + answer['ft']

    def totals(group, action):
        return tuple(map(sum, zip(*(outcome(q, i, action(q)) for q in group for i in range(16)))))

    for label in ('fit', 'selection'):
        group = split[label]
        target = report['controls']['nested_fit' if label == 'fit' else label]
        n = 16 * len(group)
        kept = [q for q in group if not earlier[q]]
        short = [q for q in group if earlier[q]]
        assert len(short) == target['shortened'] and all(earlier[q] in (256, 512, 1024) for q in short)
        kh, kt = totals(kept, lambda q: 0)
        sh, st = totals(short, earlier.get)
        dh, dt = totals(short, lambda q: 0)
        close(kh / n, target['no_answer']['accuracy'])
        close(kt / n, target['no_answer']['mean_tokens'])
        close((kh + sh) / n, target['routed']['accuracy']['value'])
        close((kt + st) / n, target['routed']['mean_tokens']['value'])
        close(st / dt, target['matched_share']['value'])
        close((sh - dh * st / dt) / n, target['short_answer_gain']['value'])
        close((kh + dh * st / dt) / n, target['matched']['accuracy']['value'])
        expected = (kh + dh) * (kt + st) / (kt + dt) / n
        close(expected, target['random']['accuracy']['value'])
        cap = target['cap_on_short']
        hits, cost = 0., 0.
        for c, p in [(cap['lower_cap'], 1 - cap['upper_share']), (cap['upper_cap'], cap['upper_share'])]:
            for q in short:
                for i in range(16):
                    hit, tokens = outcome(q, i, 0)
                    hits += p * hit * (tokens <= c)
                    cost += p * min(tokens, c)
        close(cost, st)
        close((hits + kh) / n, cap['overall_accuracy'])

    n = 16 * len(ids)
    for budget in (0, 256, 512, 1024, 2048):
        hits, cost = totals(ids, lambda q: budget)
        close(hits / n, report['fixed'][f'1:{budget}']['accuracy'])
        close(cost / n, report['fixed'][f'1:{budget}']['mean_tokens'])
    for m in MODES:
        for row in routes:
            limit = report['limits'][row['fold']][m]
            action = 0 if limit is not None and float(row[m + '_score']) >= limit else 2048
            assert int(row[m]) == action
        hits, cost = totals(ids, lambda q: int(choices[q][m]))
        record = report['results'][m]
        close(hits / n, record['accuracy']['value'])
        close(cost / n, record['mean_tokens']['value'])
        reference = 0.
        for a in report['fixed'].values():
            for b in report['fixed'].values():
                x, y = a['mean_tokens'], b['mean_tokens']
                if x <= cost / n:
                    reference = max(reference, a['accuracy'])
                    if y > cost / n:
                        p = (cost / n - x) / (y - x)
                        reference = max(reference, a['accuracy'] + p * (b['accuracy'] - a['accuracy']))
        close(reference, record['frontier_accuracy'])
        print(m, hits, 'correct in', cost, 'tokens')
    check_replays(report, choices)
    print('Reconstructed both control panels, all 400 routing decisions and four serving workloads.')


if __name__ == '__main__':
    verify()
