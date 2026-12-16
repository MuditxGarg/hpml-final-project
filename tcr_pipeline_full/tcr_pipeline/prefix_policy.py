"""Fit and evaluate causal checkpoint policies on the development archive only."""
import argparse
import csv
import gzip
import io
import json
import math
from pathlib import Path
import platform

import numpy as np
from scipy import sparse
import scipy
import sklearn
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler

import budget_routing as old
import prefix_bounds as bounds


STUDY = bounds.STUDY
CHECKS = bounds.CHECKS
FULL = bounds.FULL
B = old.BUDGETS
FEATURES = ('prefix', 'prompt')
SCORES = ('net', 'error')
GOALS = ('savings', 'quality')
KEYS = tuple(m + '_' + s for m in FEATURES for s in SCORES)
SEED = 20261230


def visible(prompt, history):
    """History contains only normalized readout keys and their observed output lengths."""
    key = history[-1][0]
    if not key:
        return None
    result = {'prompt': math.log(prompt), 'answer': key, 'integer': key.lstrip('+-').isdigit(),
              'digit_fraction': sum(c.isdigit() for c in key) / len(key),
              'fraction': '/' in key or 'frac' in key, 'negative': '-' in key,
              'all_match': all(k == key for k, _ in history)}
    for j, (k, tokens) in enumerate(history):
        result[f'match_{j}'] = key == k
        result[f'length_{j}'] = math.log1p(len(k or ''))
        result[f'tokens_{j}'] = math.log1p(tokens)
    return result


class Paths:
    def __init__(self, questions):
        self.ids = [q['id'] for q in questions]
        self.q = np.repeat(np.arange(len(questions)), old.REPEATS)
        traces = [t for q in questions for t in q['traces']]
        self.length = np.array([t['L'] for t in traces])
        if len(self.length) != len(self.q) or np.any((self.length <= 0) | (self.length > FULL)):
            raise ValueError('Incomplete reasoning trajectory')
        self.history = [[] for _ in CHECKS]
        self.agree = np.zeros((len(traces), len(CHECKS)), bool)
        self.valid = np.zeros_like(self.agree)
        for i, t in enumerate(traces):
            history = []
            for j, b in enumerate(CHECKS):
                answer = t['b'][str(b)]
                history.append((answer['key'], answer['ft']))
                active = self.length[i] > b
                info = visible(questions[self.q[i]]['prompt_tokens'], history) if active else None
                self.history[j].append(info)
                self.valid[i, j] = info is not None
                self.agree[i, j] = self.valid[i, j] and j > 0 and history[-2][0] == history[-1][0]
        raw = old.outcomes(questions).reshape(len(traces), len(B), 2)
        thinking = np.minimum(self.length[:, None], B[None, :])
        self.base = np.stack((raw[:, :, 0], thinking, raw[:, :, 1]), axis=-1)
        self.probed = self.base.copy()
        for j, b in enumerate(CHECKS):
            charge = np.where(self.length > b, raw[:, j+1, 1] - b, 0)
            self.probed[:, j+2:, 2] += charge[:, None]

    def outcomes(self, indices, probing=True):
        values = self.probed if probing else self.base
        return values[np.arange(len(self.q)), indices]


def project(features, train):
    """Keep the training span. A linear fit has zero coefficient orthogonal to it."""
    z = StandardScaler().fit(features[train]).transform(features) / np.sqrt(features.shape[1])
    return z @ np.linalg.qr(z[train].T, mode='reduced')[0]


def probability(x, y, test):
    if len(np.unique(y)) == 1:
        return np.full(test.shape[0], y[0], float)
    model = LogisticRegression(C=1., solver='lbfgs', max_iter=2000, tol=1e-5)
    model.fit(x, y)
    if np.any(model.n_iter_ >= 2000):
        raise RuntimeError('Logistic fit reached iteration limit')
    return model.predict_proba(test) @ model.classes_


def fit(data, hidden, train, test):
    if np.intersect1d(train, test).size:
        raise ValueError('Training and test overlap')
    representation = project(hidden, train)
    train_rows, test_rows = (np.isin(data.q, indices) for indices in (train, test))
    predictions = {key: np.full(data.valid.shape, np.inf) for key in KEYS}
    for j, b in enumerate(CHECKS):
        a = np.flatnonzero(data.valid[:, j] & train_rows)
        c = np.flatnonzero(data.valid[:, j] & test_rows)
        if not len(c):
            continue
        if not len(a):
            raise ValueError('No training examples for checkpoint')
        encoding = DictVectorizer()
        x = encoding.fit_transform([data.history[j][i] for i in a])
        z = encoding.transform([data.history[j][i] for i in c])
        current = data.base[a, j+1, 0]
        net = data.base[a, -1, 0] - current
        for name in FEATURES:
            if name == 'prompt':
                x = sparse.hstack([x, representation[data.q[a]]], format='csr')
                z = sparse.hstack([z, representation[data.q[c]]], format='csr')
            remaining = Ridge(alpha=1., solver='lsqr', tol=1e-7).fit(x, data.length[a] - b).predict(z)
            predictions[name + '_net'][c, j] = probability(x, net, z) / (np.clip(remaining, 100, FULL - b) / 1000)
            predictions[name + '_error'][c, j] = probability(x, 1 - current, z)
    return predictions


def first(accepted):
    """Return action indices. The first eligible checkpoint overrides all later decisions."""
    return np.where(accepted.any(axis=1), accepted.argmax(axis=1) + 1, len(B) - 1)


def apply(scores, limit):
    return first(np.isfinite(scores) & (scores <= (-np.inf if limit is None else limit)))


def select(scores, probed):
    """Sweep score events in order, updating only the paths whose first exit changes."""
    n = len(scores)
    rows, cols = np.where(np.isfinite(scores))
    values = scores[rows, cols]
    order = np.argsort(values, kind='stable')
    stop = np.full(n, len(B) - 1)
    correct, thinking = probed[:, -1, :2].sum(axis=0)
    initial, baseline = int(correct), int(thinking)
    points = [(int(correct), 0, None)]
    for pos, k in enumerate(order):
        i, j = rows[k], cols[k] + 1
        if j < stop[i]:
            correct += probed[i, j, 0] - probed[i, stop[i], 0]
            thinking += probed[i, j, 1] - probed[i, stop[i], 1]
            stop[i] = j
        if pos + 1 == len(order) or values[k] != values[order[pos+1]]:
            points.append((int(correct), int(baseline - thinking), float(values[k])))
    feasible = [p for p in points if 4 * p[1] >= baseline]
    safe = [p for p in points if 100 * (initial - p[0]) <= n]
    return dict(savings=max(feasible, key=lambda p: (p[0], p[1]))[2] if feasible else None,
                quality=max(safe, key=lambda p: (p[1], p[0]))[2], infeasible=not feasible)


def crossfit(data, hidden):
    folds = np.full(len(data.ids), -1)
    limits = {}
    predictions = {k: np.full(data.valid.shape, np.inf) for k in KEYS}
    actions = {k + '_' + goal: np.full(len(data.q), -1) for k in KEYS for goal in GOALS}
    for fold, (train, test) in enumerate(KFold(5, shuffle=True, random_state=20261221).split(data.ids)):
        print('Training outer fold', fold, flush=True)
        folds[test] = fold
        limits[fold] = {}
        inner = {k: np.full(data.valid.shape, np.inf) for k in KEYS}
        for a, c in KFold(3, shuffle=True, random_state=20261229 + fold).split(train):
            held = fit(data, hidden, train[a], train[c])
            mask = np.isin(data.q, train[c])
            for key in KEYS:
                inner[key][mask] = held[key][mask]
        held = fit(data, hidden, train, test)
        training, testing = (np.isin(data.q, ids) for ids in (train, test))
        for key in KEYS:
            if not np.array_equal(np.isfinite(inner[key][training]), data.valid[training]):
                raise ValueError('Missing training score')
            cutoff = select(inner[key][training], data.probed[training])
            limits[fold][key] = cutoff
            predictions[key][testing] = held[key][testing]
            for goal in GOALS:
                actions[key + '_' + goal][testing] = apply(held[key][testing], cutoff[goal])
    for score in predictions.values():
        if not np.array_equal(np.isfinite(score), data.valid):
            raise ValueError('Missing held-out score')
    return folds, limits, predictions, actions


def evaluate(data, policies, draws=10000):
    rng = np.random.default_rng(SEED)
    n = len(data.ids)
    w = np.vstack((np.ones(n), rng.multinomial(n, np.full(n, 1/n), size=draws)))
    full = data.base[:, -1]
    direct = data.base[:, 0]

    def interval(values):
        return dict(value=float(values[0]), ci95=np.quantile(values[1:], [.025, .975]).tolist())

    def resample(raw):
        return (w @ raw.reshape(n, old.REPEATS, 3).sum(axis=1)).T

    def rate(counts):
        return 1000 * counts[0] / counts[2]

    ref = resample(full)
    base = rate(resample(direct))
    result = {}
    for name, indices in policies.items():
        raw = data.outcomes(indices, probing=name not in ('full', 'direct'))
        stats = resample(raw)
        gap = interval((stats[0] - ref[0]) / len(data.q))
        saved = interval(1 - stats[1] / ref[1])
        efficiency = interval(rate(stats) - base)
        passes = saved['value'] >= .25 and gap['ci95'][0] >= -.02
        result[name] = dict(correct=int(stats[0, 0]), thinking=int(stats[1, 0]), generated=int(stats[2, 0]),
                            accuracy=interval(stats[0] / len(data.q)), gap=gap, saved_thinking=saved,
                            saved_generated=interval(1 - stats[2] / ref[2]), correct_per_1000=interval(rate(stats)),
                            rate_gap=efficiency, screen=passes if name != 'direct' else None,
                            extra_screen=passes and efficiency['ci95'][0] > 0 if name != 'direct' else None,
                            stops={int(b): int((B[indices] == b).sum()) for b in B})
        if name != 'direct':
            result[name].update(wrong_early=int(((indices < len(B)-1) & (raw[:, 0] == 0)).sum()),
                                lost=int((raw[:, 0] < full[:, 0]).sum()),
                                gained=int((raw[:, 0] > full[:, 0]).sum()))
    return result


def write_scores(path, data, folds, scores, actions):
    with path.open('xb') as file, gzip.GzipFile(fileobj=file, mode='wb', filename='', mtime=0) as gz:
        with io.TextIOWrapper(gz, newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(['question', 'lane', 'fold', *[f'{k}_{b}' for k in KEYS for b in CHECKS], *actions])
            for i, q in enumerate(data.q):
                pred = [v if np.isfinite(v) else '' for key in KEYS for v in scores[key][i]]
                writer.writerow([data.ids[q], i % old.REPEATS, folds[q], *pred, *(B[a[i]] for a in actions.values())])


def run(output, hidden):
    if output.exists():
        raise FileExistsError(output)
    questions, features, hashes = old.inputs(hidden)
    data = Paths(questions)
    folds, limits, predictions, actions = crossfit(data, features[:, 1:])
    actions.update(first=first(data.valid), agreement=first(data.agree),
                   full=np.full(len(data.q), len(B)-1), direct=np.zeros(len(data.q), dtype=int))
    results = evaluate(data, actions)
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'predictions.csv.gz'
    write_scores(path, data, folds, predictions, actions)
    report = dict(questions=len(data.ids), lanes=old.REPEATS, draws=10000, seed=SEED,
                  results=results, limits=limits, predictions=old.digest(path),
                  sources=dict(rollouts_v2=hashes, hidden=old.digest(hidden), split=old.digest(bounds.SPLIT),
                               code=old.digest(Path(__file__)), study=old.digest(STUDY / 'prediction-design.md'),
                               routing=old.digest(Path(old.__file__)), bounds=old.digest(Path(bounds.__file__))),
                  versions=dict(python=platform.python_version(), numpy=np.__version__,
                                scipy=scipy.__version__, sklearn=sklearn.__version__))
    (output / 'predictions.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    for name, record in results.items():
        print(name, record['correct'], record['gap']['ci95'], record['saved_thinking']['value'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hidden', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.output, args.hidden)
