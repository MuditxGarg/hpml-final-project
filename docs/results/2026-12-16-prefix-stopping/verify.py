"""Check finite-sample optima and replay held-out choices from the pre-merge archives."""
from collections import Counter
import csv
import gzip
import hashlib
import heapq
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
PIPELINE = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
LABELS = PIPELINE / 'tcr_results/main'
CHECKS = (256, 512, 1024)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def labels(folder, key, ids):
    return {q['id']: q[key] for path in sorted((LABELS / folder).glob('chunk_*.json'))
            for q in json.loads(path.read_text()) if q['id'] in ids}


def optimum_value(choices, correct_value, cost_value, floor):
    """Maximize a linear payoff first, then pay the smallest regrets for binding quality."""
    score = hits = 0
    regrets = []
    for row in choices:
        values = [(ok * correct_value - cost * cost_value, ok) for ok, cost, _ in row]
        best, hit = max(values)
        score += best
        hits += hit
        if not hit and any(ok for _, ok in values):
            regrets.append(best - max(v for v, ok in values if ok))
    extra = max(0, floor - hits)
    assert extra <= len(regrets)
    return score - sum(heapq.nsmallest(extra, regrets))


def check_bounds(traces, summary):
    floor = summary['minimum']
    assert floor == sum(t['b']['2048']['ok'] for t in traces) - 128
    for name, estimates in summary['schedules'].items():
        skip = name == 'skip_unused'
        probes = CHECKS if skip else tuple(map(int, name.split('+')))
        rows = []
        for t in traces:
            answers = t['b']
            options = []
            for b in (*probes, 2048):
                a = answers[str(b)]
                if b < 2048 and (b >= t['L'] or not a['key']):
                    continue
                cost = min(b, t['L']) + a['ft']
                if not skip:
                    cost += sum(answers[str(p)]['ft'] for p in probes if p < min(b, t['L']))
                options.append((int(a['ok']), cost, b < 2048 and not a['ok']))
            rows.append(options)
        for mode in ('correct_exits', 'no_lost', 'any'):
            choices = [[v for v in row if not v[2] or mode == 'any' or (mode == 'no_lost' and not row[-1][0])]
                       for row in rows]
            ratio = estimates[mode]['efficient']
            low = estimates[mode]['cheapest']
            assert low['correct'] >= floor and ratio['correct'] >= floor
            assert optimum_value(choices, ratio['generated'], ratio['correct'], floor) == 0
            assert optimum_value(choices, 0, 1, floor) == -low['generated']
        for label, record in estimates['necessary_errors'].items():
            d = summary[label]
            penalty = []
            best = 0
            for row in rows:
                payoffs = [(hit*d['generated'] - tokens*d['correct'], wrong) for hit, tokens, wrong in row]
                value = max(v for v, _ in payoffs)
                best += value
                penalty.append(value - max(v for v, wrong in payoffs if not wrong))
            assert record['possible'] == (best > 0)
            if best > 0:
                n = record['minimum_wrong_early']
                losses = sorted(penalty, reverse=True)
                assert best - sum(losses[n:]) > 0
                assert n == 0 or best - sum(losses[n-1:]) <= 0
    print('Verified all schedule optima and necessary early error counts.')


def check_predictions(expected, ids, original, direct, directory=HERE):
    f = directory / 'predictions.csv.gz'
    assert sha(f) == expected['predictions']
    raw = expected['sources']
    assert sha(PIPELINE / 'prefix_policy.py') == raw['code']
    assert sha(PIPELINE / 'budget_routing.py') == raw['routing']
    assert sha(HERE / 'prediction-design.md') == raw['study']
    pending = {(q, i) for q in ids for i in range(16)}
    folds, result = {}, {m: Counter() for m in expected['results']}
    stops = {m: Counter() for m in result}
    with gzip.open(f, 'rt') as stream:
        for r in csv.DictReader(stream):
            q, i = r['question'], int(r['lane'])
            pending.remove((q, i))
            assert folds.setdefault(q, r['fold']) == r['fold']
            t = original[q][i]
            a = t['b']
            eligible = [p for p in CHECKS if p < t['L'] and a[str(p)]['key']]
            agreed = [p for p in eligible if p > 256 and a[str(p)]['key'] == a[str(p//2)]['key']]
            selections = dict(full=2048, direct=0, first=min(eligible + [2048]), agreement=min(agreed + [2048]))
            for model, limits in expected['limits'][r['fold']].items():
                assert [p for p in CHECKS if r[f'{model}_{p}']] == eligible
                for goal in ('savings', 'quality'):
                    cap = limits[goal]
                    acceptable = [p for p in eligible if cap is not None and float(r[f'{model}_{p}']) <= cap]
                    selections[f'{model}_{goal}'] = min(acceptable + [2048])
            assert selections.keys() == result.keys()
            for name, b in selections.items():
                assert b == int(r[name])
                stops[name][str(b)] += 1
                counts = result[name]
                if b == 0:
                    sample = direct[q][i]
                    counts.update(correct=int(sample['ok'] and sample['fin'] and sample['ft'] <= 2048),
                                  generated=min(sample['ft'], 2048))
                    continue
                hit = int(a[str(b)]['ok'])
                final = int(a['2048']['ok'])
                thinking = min(t['L'], b)
                extra = 0 if name == 'full' else sum(a[str(p)]['ft'] for p in CHECKS if p < thinking)
                counts.update(correct=hit, thinking=thinking, generated=thinking + extra + a[str(b)]['ft'],
                              lost=int(hit < final), gained=int(hit > final), wrong_early=int(b < 2048 and not hit))
    assert not pending and Counter(folds.values()) == {str(i): 80 for i in range(5)}
    for name, totals in result.items():
        report = expected['results'][name]
        assert all(report[k] == totals[k] for k in ('correct', 'thinking', 'generated', 'lost', 'gained', 'wrong_early')
                   if k in report)
        assert all(stops[name][b] == total for b, total in report['stops'].items())
    print('Verified all', len(result), 'policies on 6,400 held-out paths.')


def verify(directory=HERE):
    if not __debug__:
        raise RuntimeError('Run without -O')
    summary = json.loads((HERE / 'bounds.json').read_text())
    expected = json.loads((directory / 'predictions.json').read_text())
    raw = summary['sources']
    assert raw['code'] == sha(PIPELINE / 'prefix_bounds.py') == expected['sources']['bounds']
    assert raw['design'] == sha(HERE / 'design.md')
    split_file = HERE.parent / '2026-12-16-budget-routing/inputs/split.json'
    assert raw['split'] == sha(split_file) == expected['sources']['split']
    assert raw['rollouts_v2'] == expected['sources']['rollouts_v2']
    for path, digest in raw['rollouts_v2'].items():
        assert digest == sha(LABELS / 'rollouts_v2' / path)
    split = json.loads(split_file.read_text())
    ids = set(split['fit'] + split['selection'])
    assert len(ids) == 400 and ids.isdisjoint(split['confirmation'])
    original = labels('rollouts', 'traces', ids)
    direct = labels('rollouts_nothink_cap', 'samples', ids)
    traces = [t for q in sorted(ids) for t in original[q]]
    assert len(traces) == 6400
    for label in ('direct', 'strongest_cap'):
        ref = summary[label]
        hits = tokens = 0
        for samples in direct.values():
            for sample in samples:
                hits += int(sample['ft'] <= ref['cap'] and sample['fin'] and sample['ok'])
                tokens += min(ref['cap'], sample['ft'])
        assert hits == ref['correct'] and tokens == ref['generated']
    check_bounds(traces, summary)
    check_predictions(expected, ids, original, direct, directory)


if __name__ == '__main__':
    verify()
