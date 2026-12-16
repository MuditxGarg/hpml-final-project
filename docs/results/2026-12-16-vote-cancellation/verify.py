"""Verify archived work savings by counting favorable orders of each unordered subset."""
from collections import Counter, defaultdict
import csv
from itertools import combinations
import json
import math
from pathlib import Path

from clocks import DECEMBER, HERE, REPORTS, SPLIT, digest, run as check_clocks


PIPELINE = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
ORDERS = 16 * 15 * 14 * 13


def favorable(first, second, third):
    """Number of 24 label orders certified after two and three distinct finishes."""
    two = 12 if first and first == second else 0
    counts = Counter(k for k in (first, second, third) if k)
    if not counts:
        return two, 0
    biggest = max(counts.values())
    if len(counts) == 1:
        # The first lane for this key must precede the only remaining lane.
        return two, 24 * biggest // (biggest + 1)
    # With two matching plus a distinct key, the pair must include lane zero.
    # Otherwise an adversarial final vote can break a tie or change the output.
    return two, 12 if biggest == 2 else 0


def independent(samples):
    sums = Counter()
    chronological = sorted([(a['ft'], a['key']) for a in samples], key=lambda pair: pair[0])
    for (a, first), (b, second), (c, third), (d, _) in combinations(chronological, 4):
        two, three = favorable(first, second, third)
        assert two <= three
        sums['tokens'] += 24 * (a + b + c + d)
        sums['rounds'] += 24 * d
        # At equal times the interval vanishes, so within-time order does not matter.
        sums['early_rounds'] += two * (c - b) + three * (d - c)
        sums['two_lane_work'] += 2 * two * (c - b)
        sums['one_lane_work'] += three * (d - c)
        for delay in (0, 32, 128):
            sums[delay] += two * (max(0, c - b - delay) + max(0, d - b - delay))
            sums[delay] += (three - two) * max(0, d - c - delay)
    assert sums[0] == sums['two_lane_work'] + sums['one_lane_work']
    return sums


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    meta = json.loads((HERE / 'results.json').read_text())
    src = meta['sources']
    assert digest(HERE / 'design.md') == src['design']
    assert digest(PIPELINE / 'vote_cancellation.py') == src['code']
    assert digest(PIPELINE / 'allocation_controls.py') == src['allocation']
    assert digest(PIPELINE / 'budget_routing.py') == src['routing']
    assert digest(HERE / 'questions.csv') == src['totals']
    assert digest(SPLIT) == src['split']
    split = json.loads(SPLIT.read_text())
    ids = set(split['fit'] + split['selection'])
    assert len(ids) == meta['questions'] == 400 and ids.isdisjoint(split['confirmation'])
    assert meta['orders_per_question'] == ORDERS
    observations = defaultdict(dict)
    with (HERE / 'questions.csv').open() as f:
        for row in csv.DictReader(f):
            q, name = row.pop('question'), row.pop('policy')
            assert name not in observations[q]
            observations[q][name] = {k: int(v) for k, v in row.items()}
    assert observations.keys() == ids
    overall = Counter()
    consumed = set()
    for filename, sha in sorted(src['rollouts_v2'].items()):
        path = PIPELINE / 'tcr_results/main/rollouts_v2' / filename
        assert digest(path) == sha
        for q in json.loads(path.read_text()):
            if q['id'] not in ids:
                continue
            assert q['id'] not in consumed
            consumed.add(q['id'])
            samples = [t['b']['0'] for t in q['traces']]
            assert len(samples) == 16
            sums = independent(samples)
            overall.update(sums)
            row = observations[q['id']]
            assert row.keys() == meta['results'].keys()
            assert row['fixed4']['tokens'] == sums['tokens']
            assert row['fixed4']['rounds'] == sums['rounds']
            for name, delay in [('parallel', 0), ('delay32', 32), ('delay128', 128)]:
                assert row[name]['tokens'] == sums['tokens'] - sums[delay]
                assert row[name]['rounds'] == sums['rounds'] - sums['early_rounds']
            for name in ('parallel', 'delay32', 'delay128', 'pairs', 'serial'):
                assert row[name]['changed'] == row[name]['lost'] == row[name]['gained'] == 0
            for stats in row.values():
                assert stats['correct'] == row['fixed4']['correct'] + stats['gained'] - stats['lost']
    assert consumed == ids
    for name, estimates in meta['results'].items():
        for metric in next(iter(observations.values()))[name]:
            value = sum(row[name][metric] for row in observations.values()) / (len(ids) * ORDERS)
            assert math.isclose(value, estimates[metric]['value'], abs_tol=1e-12)
    print('All parallel savings verified on', len(ids) * ORDERS, 'ordered votes.')
    print('Saved tokens while two or one samples pending, per vote',
          *(overall[k] / (len(ids) * ORDERS) for k in ('two_lane_work', 'one_lane_work')))
    check_clocks()
    with (HERE / 'clocks.csv').open() as f:
        clocks = list(csv.DictReader(f))
    for panel, (_, study, _) in DECEMBER.items():
        cohort = {(r['question'], int(r['block'])): r for r in clocks if r['panel'] == panel}
        raw = (REPORTS / study / 'scored.jsonl').read_text()
        scores = [json.loads(line) for line in raw.splitlines()]
        for arm in ('1:0', '4:0', '1:2048'):
            records = [r for r in scores if not r['policy'] and r['chosen'] == arm
                       and (r['question'], r['seed']) in cohort]
            assert len(records) == len({(r['question'], r['seed']) for r in records}) == len(cohort)
            if arm == '4:0':
                for record in records:
                    expected = cohort[record['question'], record['seed']]
                    assert record['correct'] == int(expected['correct'])
                    assert record['latency_s'] == float(expected['latency'])
            print(panel, arm, 'timely at tight and loose deadlines',
                  *(sum(r[k] for r in records) for k in ('correct_tight', 'correct_loose')))


if __name__ == '__main__':
    verify()
