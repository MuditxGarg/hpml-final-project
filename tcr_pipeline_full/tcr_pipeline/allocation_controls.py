"""Evaluate the contribution of short answers, and cost-first fallback to full reasoning."""
import argparse
from collections import defaultdict
import csv
from functools import lru_cache
import json
from math import comb
from pathlib import Path
import platform

import numpy as np
import sklearn
from sklearn.model_selection import KFold

import budget_routing as old


STUDY = old.REPORTS / '2026-12-16-allocation'
REPLAYS = {
    '4080': '2026-11-22-controller-150q-three-seeds-4080/fixed/scored.jsonl',
    'A6000': '2026-11-30-varying-load-a6000/run/scored.jsonl',
}
MODES = ('proficiency', 'benefit', 'length')
WIDTHS = (1, 2, 4, 8, 16)
CAPS = (512, 1024, 1536)
SEED = 20261227


def weights(n, draws=10000):
    boot = np.random.default_rng(SEED).multinomial(n, np.full(n, 1 / n), size=draws)
    return np.vstack((np.ones(n), boot)) / n


def interval(values):
    return dict(value=float(values[0]), ci95=np.quantile(values[1:], [.025, .975]).tolist())


def rates(results):
    return 1000 * results[:, 0] / results[:, 1]


def describe(results):
    return dict(accuracy=interval(results[:, 0]), mean_tokens=interval(results[:, 1]),
                correct_per_1000=interval(rates(results)))


def cap_match(direct, budget):
    """Best adjacent cap interpolation at a given mean cost, with unfinished responses wrong."""
    success, lengths = direct.reshape(-1, 2).T
    grid = np.arange(2049)
    costs = np.cumsum(len(lengths) - np.cumsum(np.bincount(lengths, minlength=2049))[:-1])
    costs = np.r_[0., costs] / len(lengths)
    hits = np.cumsum(np.bincount(lengths, weights=success, minlength=2049)) / len(lengths)
    upper = min(int(costs.searchsorted(budget)), 2048)
    lower = max(0, upper - 1)
    span = costs[upper] - costs[lower]
    p = np.clip((budget - costs[lower]) / span, 0., 1.) if span else 0.
    return dict(lower_cap=lower, upper_cap=upper, upper_share=float(p),
                tokens=float(costs[lower] + p * span), accuracy=float(hits[lower] + p * (hits[upper] - hits[lower])))


def short_controls(raw, choices, draws=10000):
    """Use only the previously published choices. Match work by costs, never by grades."""
    chosen = raw[np.arange(len(raw)), :, choices].mean(axis=1)
    direct = raw[:, :, 0].mean(axis=1)
    short = choices > 0
    w = weights(len(raw), draws)
    routed, all_direct = w @ chosen, w @ direct
    kept = w @ (direct * (~short)[:, None])
    potential, used = w @ (direct * short[:, None]), w @ (chosen * short[:, None])
    share = np.minimum(1, np.divide(used[:, 1], potential[:, 1],
                                   out=np.zeros(len(w)), where=potential[:, 1] > 0))
    matched = kept + share[:, None] * potential
    random = all_direct * np.minimum(1, routed[:, 1] / all_direct[:, 1])[:, None]
    cap = cap_match(raw[short, :, 0], chosen[short, 1].mean())
    fraction = short.mean()
    cap.update(overall_accuracy=float(kept[0, 0] + fraction * cap['accuracy']),
               overall_cost=float(kept[0, 1] + fraction * cap['tokens']))
    return dict(questions=len(raw), shortened=int(short.sum()), direct=describe(all_direct),
                routed=describe(routed), no_answer=dict(accuracy=float(kept[0, 0]), mean_tokens=float(kept[0, 1]),
                                                       correct_per_1000=float(rates(kept[:1])[0])),
                matched=describe(matched), matched_share=interval(share),
                cap_on_short=cap, random=describe(random),
                unmatched_resamples=int(np.count_nonzero(used[1:, 1] > potential[1:, 1])),
                short_group_accuracy=float(chosen[short, 0].mean()),
                short_group_direct_accuracy=float(direct[short, 0].mean()),
                allocation_gain=interval(matched[:, 0] - random[:, 0]),
                short_answer_gain=interval(routed[:, 0] - matched[:, 0]),
                total_gain=interval(routed[:, 0] - random[:, 0]))


@lru_cache(maxsize=None)
def vote_distribution(groups, missing):
    """Count all uniform subsets by size, largest vote count and number of tied winners.

    A state stores the number of subsets and the sum over subsets of leader grades.
    Each tied key is equally likely to appear first in an exchangeable lane order.
    """
    states = {(i, 0, 0): (comb(missing, i), 0.) for i in range(missing + 1)}
    for count, correct in groups:
        next_states = defaultdict(lambda: [0, 0.])
        for (size, top, ties), (ways, total) in states.items():
            for take in range(count + 1):
                mult = comb(count, take)
                if take > top:
                    state, grade = (size + take, take, 1), ways * correct / count
                elif take and take == top:
                    state, grade = (size + take, top, ties + 1), total + ways * correct / count
                else:
                    state, grade = (size + take, top, ties), total
                next_states[state][0] += mult * ways
                next_states[state][1] += mult * grade
        states = next_states
    n = sum(g[0] for g in groups) + missing
    result = [0.] * (n + 1)
    for (size, _, ties), (_, grade) in states.items():
        if ties:
            result[size] += grade / (ties * comb(n, size))
    return result


def votes(answers):
    grouped = defaultdict(list)
    for answer in answers:
        if answer['key']:
            grouped[answer['key']].append(answer['ok'])
    counts = tuple(sorted((len(v), sum(v)) for v in grouped.values()))
    return vote_distribution(counts, len(answers) - sum(c for c, _ in counts))


def fixed_table(questions, raw):
    """Returns [question, action, (success probability, expected generated tokens)]."""
    data = {}
    for i, b in enumerate(old.BUDGETS):
        probs = np.array([votes([t['b'][str(b)] for t in q['traces']]) for q in questions])
        costs = raw[:, :, i, 1].mean(axis=1)
        if not np.allclose(probs[:, 1], raw[:, :, i, 0].mean(axis=1)):
            raise ValueError('Empty successful answer or inconsistent grades')
        for n in WIDTHS:
            data[f'{n}:{b}'] = np.column_stack((probs[:, n], costs * n))
    hit, tokens = raw[:, :, 0].transpose(2, 0, 1)
    for cap in CAPS:
        data[f'cap-{cap}'] = np.column_stack(((hit * (tokens <= cap)).mean(axis=1),
                                              np.minimum(tokens, cap).mean(axis=1)))
    return list(data), np.stack(list(data.values()), axis=1)


def frontier(fixed, costs):
    """Maximize success with <= each row's token cost over all one- and two-arm mixtures."""
    p, t = fixed[:, :, 0], fixed[:, :, 1]
    best = np.where(t <= costs[:, None], p, -np.inf).max(axis=1)
    for a in range(p.shape[1]):
        for b in range(a):
            mask = ((t[:, a] < costs) & (costs < t[:, b])) | ((t[:, b] < costs) & (costs < t[:, a]))
            if mask.any():
                w = (costs[mask] - t[mask, a]) / (t[mask, b] - t[mask, a])
                best[mask] = np.maximum(best[mask], (1 - w) * p[mask, a] + w * p[mask, b])
    if not np.isfinite(best).all():
        raise ValueError('Cost below cheapest fixed action')
    return best


def scores(pred, features):
    direct, full = pred[:, 0], pred[:, -1]
    return dict(proficiency=direct[:, 0], length=-features[:, 0],
                benefit=(direct[:, 0] - full[:, 0]) / np.maximum(.1, (full[:, 1] - direct[:, 1]) / 1000))


def threshold(score, labels):
    """Include all equal scores together. Return None if even all groups cannot reach 30%."""
    order = np.argsort(-score, kind='stable')
    savings = labels[order, -1, 1] - labels[order, 0, 1]
    ordered = score[order]
    last = np.r_[ordered[1:] != ordered[:-1], True]
    valid = np.flatnonzero(last & (np.cumsum(savings) >= .30 * labels[:, -1, 1].sum()))
    if not valid.size:
        return None
    i = valid[0]
    return float(ordered[i] if i == len(order) - 1 else (ordered[i] + ordered[i+1]) / 2)


def fit(x, labels, train, test, seed):
    if np.intersect1d(train, test).size:
        raise ValueError('Question overlap')
    inner = np.empty_like(labels[train])
    for a, b in KFold(5, shuffle=True, random_state=seed).split(train):
        inner[b] = old.predict(x, labels, train[a], train[b])
    limits = {k: threshold(v, labels[train]) for k, v in scores(inner, x[train]).items()}
    held = scores(old.predict(x, labels, train, test), x[test])
    direct = {k: (v >= limits[k] if limits[k] is not None else np.zeros(len(test), dtype=bool))
              for k, v in held.items()}
    return held, limits, direct


def evaluate(questions, labels, fixed, routes, folds, draws=10000):
    w = weights(len(labels), draws)
    all_fixed = (w @ fixed.reshape(len(labels), -1)).reshape(len(w), -1, 2)
    direct, full = labels[:, 0], labels[:, -1]
    ref = w @ full
    grade = np.array([q['level'] for q in questions])
    best_rate = (1000 * all_fixed[:, :-len(CAPS), 0] / all_fixed[:, :-len(CAPS), 1]).max(axis=1)
    results = {}
    for name, use_direct in routes.items():
        selected = np.where(use_direct[:, None], direct, full)
        totals = w @ selected
        probabilities = np.array([use_direct[folds == f].mean() for f in folds])
        random = w @ (probabilities[:, None] * direct + (1 - probabilities[:, None]) * full)
        reference = frontier(all_fixed, totals[:, 1])
        row = describe(totals)
        row.update(direct=int(use_direct.sum()), savings=interval(1 - totals[:, 1] / ref[:, 1]),
                   gap_full=interval(totals[:, 0] - ref[:, 0]),
                   efficiency_gap=interval(rates(totals) - best_rate),
                   random=describe(random), gap_random=interval(totals[:, 0] - random[:, 0]),
                   frontier_accuracy=float(reference[0]), gap_frontier=interval(totals[:, 0] - reference))
        for group, mask in [('level_1_3', grade <= 3), ('level_4_5', grade >= 4)]:
            row[group] = dict(questions=int(mask.sum()), direct=int(use_direct[mask].sum()),
                              accuracy=float(selected[mask, 0].mean()), full=float(full[mask, 0].mean()),
                              gap=interval(weights(int(mask.sum()), draws) @ (selected[mask, 0] - full[mask, 0])))
        viable = row['savings']['value'] >= .25 and row['gap_full']['ci95'][0] >= -.02
        row['joint'] = viable and row['efficiency_gap']['ci95'][0] > 0
        row['equal_cost'] = viable and row['gap_frontier']['ci95'][0] > 0
        results[name] = row
    return results


def read_replay(path, ids):
    rows = defaultdict(dict)
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if r['question'] not in ids or r.get('policy') or r['n'] != 1 or r['budget'] not in (0, 2048):
            continue
        key = r['question'], r['seed'], r['budget']
        if key in rows[r['rate']]:
            raise ValueError('Duplicate fixed response')
        rows[r['rate']][key] = (r['correct'], r['tokens'], r['correct_loose'])
    return rows


def external(x, labels, ids, draws=10000):
    replays = {gpu: read_replay(old.REPORTS / name, set(ids)) for gpu, name in REPLAYS.items()}
    panels = [{q for q, _, _ in cells} for loads in replays.values() for cells in loads.values()]
    if not all(panel == panels[0] for panel in panels) or len(panels[0]) != 119:
        raise ValueError('Expected the same 119 eligible held-out replay questions')
    test = np.array([i for i, key in enumerate(ids) if key in panels[0]])
    train = np.setdiff1d(np.arange(len(ids)), test)
    _, limits, routes = fit(x, labels, train, test, 20261228)
    w = weights(len(test), draws)
    results = {}
    for gpu, loads in replays.items():
        for load, cells in loads.items():
            seeds = sorted({seed for _, seed, _ in cells})
            if len(seeds) != 3 or len(cells) != 2 * len(test) * len(seeds):
                raise ValueError('Incomplete replay')
            direct, full = [np.array([[cells[ids[i], s, b] for s in seeds] for i in test]).mean(axis=1)
                            for b in (0, 2048)]
            ref = w @ full
            report = {}
            for name, use in {**routes, 'direct': np.ones(len(test), bool), 'full': np.zeros(len(test), bool)}.items():
                totals = w @ np.where(use[:, None], direct, full)
                report[name] = dict(accuracy=float(totals[0, 0]), mean_tokens=float(totals[0, 1]),
                                    gap_full=interval(totals[:, 0] - ref[:, 0]),
                                    saved=interval(1 - totals[:, 1] / ref[:, 1]),
                                    timely=float(totals[0, 2]), timely_gap=interval(totals[:, 2] - ref[:, 2]))
            results[gpu + '-' + load] = report
    return dict(questions=len(test), limits=limits, replay=results,
                direct={k: int(v.sum()) for k, v in routes.items()}), test, routes


def run(output, hidden):
    if output.exists():
        raise FileExistsError(output)
    questions, x, hashes = old.inputs(hidden)
    ids = [q['id'] for q in questions]
    raw = old.outcomes(questions)
    labels = raw.mean(axis=1)
    previous = old.STUDY / 'routes.csv'
    with previous.open() as f:
        rows = list(csv.DictReader(f))
    if [r['question'] for r in rows] != ids or old.digest(previous) != json.loads(
            (old.STUDY / 'routing.json').read_text())['routes_sha256']:
        raise ValueError('Previous allocations changed')
    choices = np.array([old.BUDGETS.tolist().index(int(r['efficiency'])) for r in rows])
    controls = {k: short_controls(raw[sl], choices[sl]) for k, sl in
                [('selection', slice(300, None)), ('nested_fit', slice(None, 300))]}
    print('Short-answer marginal accuracy', {k: v['short_answer_gain'] for k, v in controls.items()}, flush=True)
    names, fixed = fixed_table(questions, raw)
    folds, limits = np.full(len(x), -1), {}
    routes = {m: np.zeros(len(x), dtype=bool) for m in MODES}
    predictions = {m: np.zeros(len(x)) for m in MODES}
    for fold, (train, test) in enumerate(KFold(5, shuffle=True, random_state=20261221).split(x)):
        pred, limits[fold], chosen = fit(x, labels, train, test, 20261222 + fold)
        folds[test] = fold
        for m in MODES:
            routes[m][test] = chosen[m]
            predictions[m][test] = pred[m]
    results = evaluate(questions, labels, fixed, routes, folds)
    transfer, holdout, cross = external(x, labels, ids)
    print('Proficiency', results['proficiency'], flush=True)
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'choices.csv'
    remap = {i: j for j, i in enumerate(holdout)}
    with path.open('x', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['question', 'fold', *[m + '_score' for m in MODES], *MODES, *['external_' + m for m in MODES]])
        for i, q in enumerate(ids):
            writer.writerow([q, folds[i], *(predictions[k][i] for k in MODES),
                             *(0 if routes[k][i] else 2048 for k in MODES),
                             *(('' if i not in remap else 0 if cross[k][remap[i]] else 2048) for k in MODES)])
    report = dict(questions=len(ids), repetitions=16, draws=10000, bootstrap_seed=SEED, controls=controls,
                  limits=limits, fixed={n: dict(accuracy=float(p), mean_tokens=float(t))
                                        for n, (p, t) in zip(names, fixed.mean(axis=0))},
                  results=results, external=transfer,
                  versions=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__),
                  sources=dict(rollouts_v2=hashes, prompt_archive=old.digest(hidden), previous=old.digest(previous),
                               split=old.digest(old.STUDY / 'inputs/split.json'), design=old.digest(STUDY / 'design.md'),
                               code=old.digest(Path(__file__)), imported=old.digest(Path(old.__file__)),
                               replays={name: old.digest(old.REPORTS / name) for name in REPLAYS.values()}),
                  choices=old.digest(path))
    (output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hidden', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.output, args.hidden)
