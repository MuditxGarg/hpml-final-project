"""Reconstruct routing totals from original (pre-merge) and cap-corrected labels on CPU."""
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path


HERE = Path(__file__).resolve().parent
PIPELINE = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
BUDGETS = (0, 256, 512, 1024, 2048)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def labels(folder):
    return {r['id']: r for f in sorted((PIPELINE / 'tcr_results/main' / folder).glob('chunk_*.json'))
            for r in json.loads(f.read_text())}


def direct_caps(ids, direct):
    """Optimistic post-hoc control over all direct caps, using the project's completion convention."""
    samples = [s for q in ids for s in direct[q]['samples']]
    lengths = Counter(s['ft'] for s in samples)
    correct = Counter(s['ft'] for s in samples if s['fin'] and s['ok'])
    tokens = hits = 0
    active = len(samples)
    for cap in range(1, 2049):
        active -= lengths[cap - 1]
        tokens += active
        hits += correct[cap]
        yield dict(cap=cap, accuracy=hits / len(samples), mean_tokens=tokens / len(samples),
                   correct_per_1000=1000 * hits / tokens)


def check_panel(ids, rows, report, original, direct):
    assert report['questions'] == len(ids)
    totals = {}
    for q in ids:
        traces = original[q]['traces']
        samples = direct[q]['samples']
        assert len(traces) == len(samples) == 16
        totals[q, 0] = (sum(s['ok'] and s['fin'] and s['ft'] <= 2048 for s in samples),
                        sum(min(2048, s['ft']) for s in samples))
        for b in BUDGETS[1:]:
            totals[q, b] = (sum(t['b'][str(b)]['ok'] for t in traces),
                            sum(min(t['L'], b) + t['b'][str(b)]['ft'] for t in traces))
    hard = [q for q in ids if original[q]['level'] >= 4]
    assert len(hard) == report['hard_questions']
    ref_correct, ref_tokens = [sum(totals[q, 2048][j] for q in ids) for j in (0, 1)]
    best = max(1000 * sum(totals[q, b][0] for q in ids) / sum(totals[q, b][1] for q in ids)
               for b in BUDGETS)
    caps = list(direct_caps(ids, direct))
    assert math.isclose(caps[-1]['accuracy'], report['arms']['0']['accuracy']['value'])
    assert math.isclose(caps[-1]['mean_tokens'], report['arms']['0']['mean_tokens'])
    print(len(ids), 'best direct cap in hindsight', max(caps, key=lambda r: r['correct_per_1000']))
    cost = report['arms']['efficiency']['mean_tokens']
    print(len(ids), 'most accurate direct cap at or below the efficiency router cost',
          max((r for r in caps if r['mean_tokens'] <= cost), key=lambda r: r['accuracy']))
    def matches(a, b):
        return math.isclose(a, b, abs_tol=1e-12)
    for name, arm in report['arms'].items():
        selected = {q: int(name) if name.isdigit() else int(rows[q][name]) for q in ids}
        hits, tokens = [sum(totals[q, b][j] for q, b in selected.items()) for j in (0, 1)]
        assert matches(arm['accuracy']['value'], hits / (16 * len(ids)))
        assert matches(arm['mean_tokens'], tokens / (16 * len(ids)))
        assert matches(arm['accuracy_gap']['value'], (hits - ref_correct) / (16 * len(ids)))
        assert matches(arm['generated_saved']['value'], 1 - tokens / ref_tokens)
        assert matches(arm['correct_per_1000']['value'], 1000 * hits / tokens)
        assert matches(arm['efficiency_gap']['value'], 1000 * hits / tokens - best)
        assert matches(arm['hard_accuracy'], sum(totals[q, selected[q]][0] for q in hard) / (16 * len(hard)))
        if name.isdigit():
            continue
        counts = Counter(selected.values())
        assert arm['by_budget'] == [counts[b] for b in BUDGETS]
        zeros = [q for q, b in selected.items() if 0 < b < 2048 and not totals[q, b][0]]
        assert len(zeros) == arm['zero_correct_intermediate']
        assert arm['zero_group_saved_vs_direct'] == sum(totals[q, 0][1] - totals[q, selected[q]][1] for q in zeros)
        assert arm['net_saved_vs_direct'] == sum(totals[q, 0][1] for q in ids) - tokens
        # Average over every reassignment of this fold's actions to each question.
        random_hits = random_tokens = 0
        for fold in {rows[q]['fold'] for q in ids}:
            group = [q for q in ids if rows[q]['fold'] == fold]
            random_hits += sum(totals[q, selected[other]][0] for q in group for other in group) / len(group)
            random_tokens += sum(totals[q, selected[other]][1] for q in group for other in group) / len(group)
        assert matches(arm['matched_random']['accuracy']['value'], random_hits / (16 * len(ids)))
        assert matches(arm['matched_random']['mean_tokens'], random_tokens / (16 * len(ids)))
        if name == 'efficiency':
            # Descriptive follow-up only. Grouping by the observed grade is unavailable at inference.
            for label, group in [('direct', [q for q in ids if selected[q] == 0]),
                                 ('zero', zeros),
                                 ('other', [q for q in ids if selected[q] != 0 and q not in zeros])]:
                print(len(ids), label, dict(
                    questions=len(group), hard=sum(q in hard for q in group),
                    routed=sum(totals[q, selected[q]][0] for q in group),
                    direct=sum(totals[q, 0][0] for q in group),
                    full=sum(totals[q, 2048][0] for q in group),
                    ever_direct=sum(totals[q, 0][0] > 0 for q in group),
                    ever_full=sum(totals[q, 2048][0] > 0 for q in group),
                    saved=sum(totals[q, 0][1] - totals[q, selected[q]][1] for q in group)))


def verification_bound(ids, original, direct):
    """Rebuild the favorable confirmation envelope before accounting for any readout."""
    best_grade = min_work = matches = 0
    for q in ids:
        for trace, sample in zip(original[q]['traces'], direct[q]['samples']):
            costs = [trace['L']]
            grades = [trace['b']['2048']['ok']]
            if sample['fin'] and sample['ft'] <= 2048 and sample['key']:
                for b in BUDGETS[1:-1]:
                    readout = trace['b'][str(b)]
                    if b < trace['L'] and readout['key'] == sample['key']:
                        costs.append(sample['ft'] + b)
                        grades.append(readout['ok'])
            matches += len(costs) > 1
            best_grade += max(grades)
            min_work += min(costs)
    return matches, best_grade, min_work


def verify():
    if not __debug__:
        raise ValueError('Run without -O to enable verification')
    routing = json.loads((HERE / 'routing.json').read_text())
    assert routing['sources']['split'] == digest(HERE / 'inputs/split.json')
    assert routing['sources']['design'] == digest(HERE / 'design.md')
    assert routing['sources']['code'] == digest(PIPELINE / 'budget_routing.py')
    assert routing['routes_sha256'] == digest(HERE / 'routes.csv')
    split = json.loads((HERE / 'inputs/split.json').read_text())
    with (HERE / 'routes.csv').open() as f:
        raw = list(csv.DictReader(f))
    rows = {r['question']: r for r in raw}
    assert len(raw) == len(rows) == 400
    assert rows.keys() == set(split['fit'] + split['selection'])
    assert not set(rows).intersection(split['confirmation'])
    assert {r['question'] for r in raw if r['fold'] == '0'} == set(split['selection'])
    assert Counter(r['fold'] for r in raw) == {'0': 100, **{str(i): 60 for i in range(1, 6)}}
    original, direct = labels('rollouts'), labels('rollouts_nothink_cap')
    bound = routing['selective_draft']
    assert verification_bound(split['fit'], original, direct) == (
        bound['paths_with_match'], bound['max_correct'], bound['min_tokens'])
    check_panel(split['fit'], rows, routing['fit_nested'], original, direct)
    check_panel(split['selection'], rows, routing['selection'], original, direct)
    print('Reconstructed five fixed budgets, five learned routes and matched mixtures on 400 questions.')


if __name__ == '__main__':
    verify()
