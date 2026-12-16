"""CPU evaluation of single-sample, prompt-only budget choices on archived trajectories."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import platform

import numpy as np
import sklearn
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parent
REPORTS = ROOT.parents[1] / 'docs/results'
STUDY = REPORTS / '2026-12-16-budget-routing'
BUDGETS = np.array([0, 256, 512, 1024, 2048])
FULL = len(BUDGETS) - 1
PRICES = np.arange(201) / 100
MODES = ('prompt', 'guarded', 'two_actions', 'efficiency', 'length')
REPEATS = 16
DRAWS = 10000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(hidden):
    """Match prompt features by ID. Only development questions supply routing labels."""
    split = json.loads((STUDY / 'inputs/split.json').read_text())
    ids = split['fit'] + split['selection']
    all_ids = ids + split['confirmation']
    if (len(split['fit']), len(ids), len(all_ids), len(set(all_ids))) != (300, 400, 500, 500):
        raise ValueError('Incomplete or overlapping question split')
    expected = json.loads((REPORTS / '2026-12-16-thinking-stops/results.json').read_text())
    hashes = expected['sources']['rollouts_v2']
    records = {}
    for name, sha in sorted(hashes.items()):
        path = ROOT / 'tcr_results/main/rollouts_v2' / name
        if digest(path) != sha:
            raise ValueError(f'Changed rollout {name}')
        for row in json.loads(path.read_text()):
            if row['id'] in records or len(row['traces']) != REPEATS:
                raise ValueError('Duplicate question or incomplete traces')
            records[row['id']] = row
    if set(records) != set(all_ids):
        raise ValueError('Unexpected rollout IDs')
    questions = [records[q] for q in ids]
    features = np.log([[q['prompt_tokens']] for q in questions])
    if hidden:
        if digest(hidden) != expected['sources']['hidden']:
            raise ValueError('Expected the December 2 prompt archive')
        with np.load(hidden, allow_pickle=False) as z:
            lookup = {q: i for i, q in enumerate(z['ids'].astype(str))}
            if len(z['ids']) != 500 or set(lookup) != set(all_ids):
                raise ValueError('Prompt IDs differ')
            vectors = z['X'][[lookup[q] for q in ids], z['layers'].tolist().index(28)]
        features = np.column_stack((features, vectors))
    return questions, features, hashes


def outcomes(questions):
    """Integer successes and total generated tokens per question, lane and action."""
    def label(t, b):
        answer = t['b'][str(b)]
        return int(answer['ok']), min(b, t['L']) + answer['ft']
    return np.array([[[label(t, b) for b in BUDGETS] for t in q['traces']] for q in questions])


def predict(x, labels, train, test):
    # One row per question. The last dimensions of labels are action and outcome.
    scaler = StandardScaler().fit(x[train])
    def transform(indices):
        z = scaler.transform(x[indices])
        if z.shape[1] > 1:
            z[:, 1:] /= np.sqrt(z.shape[1] - 1)
        return z
    model = Ridge(alpha=1., solver='cholesky')
    model.fit(transform(train), labels[train].reshape(len(train), -1))
    estimate = model.predict(transform(test)).reshape(len(test), len(BUDGETS), 2)
    estimate[:, :, 0] = estimate[:, :, 0].clip(0, 1)
    caps = np.where(BUDGETS == 0, 2048, BUDGETS + 48)
    estimate[:, :, 1] = estimate[:, :, 1].clip(0, caps)
    return estimate


def choices(predictions, mode, prices):
    """Apply costs and success predictions without access to actual outcomes."""
    p, cost = predictions.transpose(2, 0, 1)
    score = p[None] - np.asarray(prices)[:, None, None] * cost[None] / 1000
    if mode == 'two_actions':
        score[:, :, 1:FULL] = -np.inf
    elif mode == 'guarded':
        score[:, :, 1:FULL] = np.where(p[:, 1:FULL] < .5, -np.inf, score[:, :, 1:FULL])
    return score.argmax(axis=2)


def choose_price(labels, predictions, mode):
    candidates = choices(predictions, mode, PRICES)
    candidates = np.vstack((candidates, np.full(len(labels), FULL)))
    correct, tokens = labels[np.arange(len(labels)), candidates].sum(axis=1).T
    quality = correct >= labels[:, FULL, 0].sum() - .01 * len(labels)
    feasible = range(len(correct)) if mode == 'efficiency' else np.flatnonzero(quality)
    best = max(feasible, key=lambda i: (correct[i] / tokens[i], correct[i], -i))
    return None if best == len(PRICES) else float(PRICES[best])


def fit_fold(x, labels, train, test, seed):
    if np.intersect1d(train, test).size:
        raise ValueError('Training and test questions overlap')
    result, prices = {}, {}
    for features, modes in ((x, MODES[:-1]), (x[:, :1], ('length',))):
        inner = np.empty_like(labels[train])
        for a, b in KFold(5, shuffle=True, random_state=seed).split(train):
            inner[b] = predict(features, labels, train[a], train[b])
        held = predict(features, labels, train, test)
        for mode in modes:
            price = choose_price(labels[train], inner, mode)
            result[mode] = (np.full(len(test), FULL) if price is None else
                            choices(held, mode, [price])[0])
            prices[mode] = price
    return result, prices


def schedules(x, labels, n_fit=300):
    train = np.arange(n_fit)
    test = np.arange(n_fit, len(x))
    routes = {name: np.full(len(x), -1, dtype=int) for name in MODES}
    folds = np.full(len(x), -1, dtype=int)
    cutoffs = {}
    splits = [(train, test), *KFold(5, shuffle=True, random_state=20261217).split(train)]
    for f, (a, b) in enumerate(splits):
        selected, cutoffs[f] = fit_fold(x, labels, a, b, 20261218 + f)
        folds[b] = f
        for name in routes:
            routes[name][b] = selected[name]
    return routes, folds, cutoffs


def optimal(table, actions, margin=None):
    """Minimum tokens for each attainable number correct, with backtracking."""
    n = len(table)
    width = 1 + int(table[:, :, 0].max(axis=1).sum())
    unreachable = np.iinfo(np.int64).max // 2
    cost = np.full(width, unreachable, dtype=np.int64)
    cost[0] = 0
    back = np.full((n, width), -1, dtype=np.int8)
    for i, row in enumerate(table):
        new = np.full_like(cost, unreachable)
        for action in actions:
            hits, tokens = row[action]
            candidate = cost[:width-hits] + tokens
            better = candidate < new[hits:]
            new[hits:][better] = candidate[better]
            back[i, hits:][better] = action
        cost = new
    valid = np.flatnonzero(cost < unreachable)
    if margin is not None:
        valid = valid[valid >= table[:, FULL, 0].sum() - margin]
    if not len(valid):
        raise ValueError('No feasible route')
    hits = max(valid, key=lambda k: (k / cost[k], k))
    route = np.empty(n, dtype=int)
    for i in reversed(range(n)):
        route[i] = back[i, hits]
        hits -= table[i, route[i], 0]
    return route


def counts(table, route):
    selected = table[np.arange(len(table)), route]
    intermediate = (route > 0) & (route < FULL)
    zero = intermediate & (selected[:, 0] == 0)
    saved = table[:, 0, 1] - selected[:, 1]
    return dict(by_budget=np.bincount(route, minlength=len(BUDGETS)).tolist(),
                zero_correct_intermediate=int(zero.sum()),
                zero_group_saved_vs_direct=int(saved[zero].sum()),
                net_saved_vs_direct=int(saved.sum()))


def hindsight(raw):
    def score(t, r, repetitions):
        correct, tokens = t[np.arange(len(r)), r].sum(axis=0)
        return dict(correct=int(correct), generated=int(tokens),
                    accuracy=float(correct / (len(r) * repetitions)),
                    correct_per_1000=float(1000 * correct / tokens), **counts(t, r))
    results = {}
    table = raw.sum(axis=1)
    halves = [part.sum(axis=1) for part in np.split(raw, 2, axis=1)]
    for name, actions in [('two', [0, FULL]), ('five', range(len(BUDGETS)))]:
        for label, gap in [('unrestricted', None), ('quality', .02)]:
            def choose(t, repetitions):
                margin = None if gap is None else int(gap * len(t) * repetitions)
                return optimal(t, actions, margin)
            pooled = score(table, choose(table, REPEATS), REPEATS)
            held = score(np.concatenate(halves[::-1]),
                         np.concatenate([choose(t, REPEATS // 2) for t in halves]), REPEATS // 2)
            results[f'{name}_{label}'] = dict(same_samples=pooled, opposite_half=held)
    return results


def selective_bound(questions):
    """Optimistic bound for any policy returning full or a draft-confirmed readout."""
    hits = cost = direct_hits = direct_tokens = matches = 0
    for q in questions:
        for t in q['traces']:
            b = t['b']
            draft = b['0']
            direct_hits += draft['ok']
            direct_tokens += draft['ft']
            available = [k for k in (256, 512, 1024) if k < t['L'] and draft['key']
                         and b[str(k)]['key'] == draft['key']]
            matches += bool(available)
            hits += b['2048']['ok'] or any(b[str(k)]['ok'] for k in available)
            cost += min([t['L']] + [k + draft['ft'] for k in available])
    return dict(paths_with_match=matches, max_correct=hits, min_tokens=cost,
                upper_per_1000=1000 * hits / cost, direct_per_1000=1000 * direct_hits / direct_tokens)


def mixture_frontier(means, cost):
    """Best fixed mixture with expected cost at most the measured router cost."""
    eligible = [p for p, t in means if t <= cost]
    for p, t in means:
        for q, u in means:
            if t <= cost < u:
                eligible.append(p + (q - p) * (cost - t) / (u - t))
    return float(max(eligible)) if eligible else None


def summarize(table, routes, folds, levels, draws=DRAWS):
    n = len(table)
    weights = np.random.default_rng(20261220).multinomial(n, np.full(n, 1 / n), size=draws)
    weights = np.vstack((np.ones(n, dtype=int), weights)).astype(float)
    def total(values):
        return weights @ values / (n * REPEATS)
    def interval(column):
        return dict(value=float(column[0]), ci95=np.quantile(column[1:], [.025, .975]).tolist())
    def rate(t):
        return 1000 * t[:, 0] / t[:, 1]
    fixed = [total(table[:, j]) for j in range(len(BUDGETS))]
    best = np.max([rate(t) for t in fixed], axis=0)
    full = fixed[FULL]
    hard = levels >= 4
    def metrics(values):
        t = total(values)
        return dict(accuracy=interval(t[:, 0]), mean_tokens=float(t[0, 1]),
                    accuracy_gap=interval(t[:, 0] - full[:, 0]),
                    generated_saved=interval(1 - t[:, 1] / full[:, 1]),
                    correct_per_1000=interval(rate(t)), efficiency_gap=interval(rate(t) - best),
                    hard_accuracy=float(values[hard, 0].mean() / REPEATS),
                    hard_gap=float((values[hard, 0] - table[hard, FULL, 0]).mean() / REPEATS))
    results = {str(b): metrics(table[:, j]) for j, b in enumerate(BUDGETS)}
    for name, route in routes.items():
        selected = table[np.arange(n), route]
        random_mix = np.zeros_like(selected, dtype=float)
        for fold in np.unique(folds):
            inside = folds == fold
            frequencies = np.bincount(route[inside], minlength=len(BUDGETS)) / inside.sum()
            random_mix[inside] = np.einsum('qak,a->qk', table[inside], frequencies)
        row = metrics(selected)
        chosen, random = total(selected), total(random_mix)
        row.update(counts(table, route), matched_random=metrics(random_mix),
                   accuracy_vs_random=interval(chosen[:, 0] - random[:, 0]),
                   efficiency_vs_random=interval(rate(chosen) - rate(random)),
                   best_mixture_accuracy=mixture_frontier(table.mean(axis=0) / REPEATS, row['mean_tokens']))
        row['passes'] = (row['generated_saved']['value'] >= .25 and
                         row['accuracy_gap']['ci95'][0] >= -.02 and row['efficiency_gap']['ci95'][0] > 0)
        results[name] = row
    return dict(questions=n, hard_questions=int(hard.sum()), arms=results)


def run(output, hidden):
    if output.exists():
        raise FileExistsError(output)
    questions, x, sources = inputs(hidden)
    raw = outcomes(questions)
    table = raw.sum(axis=1)
    routes, folds, prices = schedules(x, table / REPEATS)
    levels = np.array([q['level'] for q in questions])
    result = dict(prices=prices, draws=DRAWS, budgets=BUDGETS.tolist(),
                  hindsight=hindsight(raw[:300]), selective_draft=selective_bound(questions[:300]),
                  sources=dict(rollouts_v2=sources, hidden=digest(hidden), code=digest(Path(__file__)),
                               design=digest(STUDY / 'design.md'), split=digest(STUDY / 'inputs/split.json')),
                  versions=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))
    for name, mask in [('selection', folds == 0), ('fit_nested', folds > 0)]:
        result[name] = summarize(table[mask], {k: r[mask] for k, r in routes.items()}, folds[mask], levels[mask])
        print(name, result[name]['arms']['prompt'], flush=True)
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'routes.csv'
    with path.open('x', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['question', 'fold', *routes])
        for i, q in enumerate(questions):
            writer.writerow([q['id'], folds[i], *(BUDGETS[a[i]] for a in routes.values())])
    result['routes_sha256'] = digest(path)
    (output / 'routing.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Fresh output directory')
    parser.add_argument('--hidden', type=Path, required=True, help='Archived layer-28 prompt features')
    args = parser.parse_args()
    run(args.output, args.hidden)
