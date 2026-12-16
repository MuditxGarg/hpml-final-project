"""Screen confidence-based exits using the archived forced answers, on CPU."""
import argparse
import csv
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import platform

import numpy as np
import scipy
from scipy.sparse import hstack
import sklearn
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler

from evaluation_data import load_data


PIPELINE = Path(__file__).resolve().parent
REPORTS = PIPELINE.parents[1] / 'docs/results'
DESIGN = REPORTS / '2026-12-16-thinking-stops/design.md'
FEATURES = REPORTS / '2026-12-02-probe-evaluation/feature-manifest.json'
SEED = 20261112
BOOTSTRAP_SEED = 20261216
REPEATS = 16
EXITS = (512, 1024)
FULL = 2048
BUDGETS = (0, 256, *EXITS, FULL)
SAVINGS = 0.25
MARGIN = 0.02


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prefix_features(prompt_tokens, answers):
    """Only past and current probe outputs are passed in, without their grades."""
    key = answers[-1][0]
    if not key or key != answers[-2][0]:
        return None
    integer = key.lstrip('+-').isascii() and key.lstrip('+-').isdigit()
    features = {
        'prompt': math.log(prompt_tokens),
        'answer': key,
        'length': math.log(len(key)),
        'integer': integer,
        'digits': sum(c.isdigit() for c in key) / len(key),
        'fraction': 'frac' in key or '/' in key,
        'minus': '-' in key,
        'all_equal': all(k == key for k, _ in answers),
    }
    for i, (earlier, tokens) in enumerate(answers):
        features[f'probe_{i}'] = math.log1p(tokens)
        features[f'chars_{i}'] = math.log1p(len(earlier or ''))
    return features


@dataclass
class Traces:
    ids: list
    length: np.ndarray
    correct: dict
    answer_tokens: dict
    features: dict

    @property
    def questions(self):
        return np.repeat(np.arange(len(self.ids)), REPEATS)

    def eligible(self, checkpoint):
        return np.array([x is not None for x in self.features[checkpoint]])

    def cost(self, stops, *, probing=True):
        """Return correctness, reasoning tokens and all generated tokens per trace."""
        thinking = np.minimum(self.length, stops)
        correct = np.zeros(len(self.length), dtype=int)
        total = thinking.copy()
        for budget in BUDGETS:
            chosen = stops == budget
            correct[chosen] = self.correct[budget][chosen]
            total[chosen] += self.answer_tokens[budget][chosen]
        if probing:
            # Earlier probes are extra generations. The returned answer was charged above.
            for budget in (256, *EXITS):
                total += (thinking > budget) * self.answer_tokens[budget]
        return np.column_stack((correct, thinking, total))


def make_traces(questions):
    ids = [q['id'] for q in questions]
    if ids != sorted(set(ids)) or any(len(q['traces']) != REPEATS for q in questions):
        raise ValueError('Expected sorted, distinct questions with 16 traces each')
    traces = [t for q in questions for t in q['traces']]
    features = {b: [] for b in EXITS}
    for question in questions:
        for t in question['traces']:
            if not 0 < t['L'] <= FULL or (not t['fin'] and t['L'] != FULL):
                raise ValueError('Incomplete reasoning trajectory')
            history = []
            for budget in (256, *EXITS):
                answer = t['b'][str(budget)]
                active = t['L'] > budget
                if not active and answer != t['b'][str(FULL)]:
                    raise ValueError('Natural answer differs after termination')
                history.append((answer['key'], answer['ft']))
                if budget in EXITS:
                    row = prefix_features(question['prompt_tokens'], history) if active else None
                    features[budget].append(row)
    correct = {b: np.array([t['b'][str(b)]['ok'] for t in traces], dtype=int) for b in BUDGETS}
    tokens = {b: np.array([t['b'][str(b)]['ft'] for t in traces]) for b in BUDGETS}
    return Traces(ids, np.array([t['L'] for t in traces]), correct, tokens, features)


def load_inputs(hidden):
    run = PIPELINE / 'tcr_results/main'
    paths = sorted((run / 'rollouts_v2').glob('chunk_*.json'))
    records = [q for path in paths for q in json.loads(path.read_text())]
    data = make_traces(sorted(records, key=lambda q: q['id']))
    if len(data.ids) != 500:
        raise ValueError('Expected all 500 MATH questions')
    if hidden and digest(hidden) != json.loads(FEATURES.read_text())['hidden_sha256']:
        raise ValueError('Expected the archived December 2 prompt features')
    # Independently reconstruct all single-sample baselines from the two original archives.
    original = load_data(run, widths=(1,), budgets=BUDGETS, hidden_path=hidden)
    if data.ids != original.ids:
        raise ValueError('Question IDs differ between label archives')
    for j, budget in enumerate(BUDGETS):
        fixed = data.cost(np.full(len(data.length), budget), probing=False)
        means = fixed.reshape(len(data.ids), REPEATS, 3).mean(axis=1)
        if not (np.array_equal(means[:, 0], original.success[:, j]) and
                np.array_equal(means[:, 2], original.tokens[:, j])):
            raise ValueError(f'Original labels disagree with merged budget {budget}')
    prompt = original.hidden[:, original.layers.index(28)] if hidden else None
    sources = {path.name: digest(path) for path in paths}
    return data, prompt, sources


def fit_risk(features, qids, losses, train, test, prompt):
    """Fit on eligible training agreements only. Each test question stays intact."""
    fit = np.isin(qids, train)
    evaluate = np.isin(qids, test)
    vectorizer = DictVectorizer()
    x_train = vectorizer.fit_transform(features[fit])
    x_test = vectorizer.transform(features[evaluate])
    if prompt is not None:
        # Scale using unique training prompts before expanding to the eligible traces.
        z = StandardScaler().fit(prompt[train]).transform(prompt) / math.sqrt(prompt.shape[1])
        x_train = hstack([x_train, z[qids[fit]]], format='csr')
        x_test = hstack([x_test, z[qids[evaluate]]], format='csr')
    model = LogisticRegression(max_iter=1000).fit(x_train, losses[fit])
    return evaluate, model.decision_function(x_test)


def fold_risks(data, train, test, inner, prompt):
    # Ineligible traces cannot exit at any threshold, including 1.
    risks = np.full((len(data.length), len(EXITS)), np.inf)
    prevalence = {}
    for j, budget in enumerate(EXITS):
        eligible = data.eligible(budget)
        features = np.asarray(data.features[budget], dtype=object)[eligible]
        qids = data.questions[eligible]
        losses = (data.correct[FULL][eligible] > data.correct[budget][eligible]).astype(int)
        scores = np.full(len(qids), np.nan)
        for fit, validate in inner:
            mask, scores_inner = fit_risk(features, qids, losses, fit, validate, prompt)
            scores[mask] = scores_inner
        held_out, scores_outer = fit_risk(features, qids, losses, train, test, prompt)
        scores[held_out] = scores_outer
        if not np.isfinite(scores).all():
            raise ValueError('Missing cross-fitted risk score')
        calibrator = LogisticRegression().fit(scores[~held_out, None], losses[~held_out])
        risks[eligible, j] = calibrator.predict_proba(scores[:, None])[:, 1]
        prevalence[budget] = float(losses[~held_out].mean())
    return risks, prevalence


def select_limits(data, rows, risks):
    """Search both limits on inner predictions, charging only the first accepted exit."""
    grid = np.arange(101) / 100
    early, late = [risk[None, :] <= grid[:, None] for risk in risks[rows].T]
    early[0] = late[0] = False

    def gains(values):
        first = early @ values[0]
        second = (~early).astype(float) @ (late * values[1]).T
        return first[:, None] + second

    lengths = data.length[rows]
    saved = gains([lengths - b for b in EXITS])
    delta = gains([data.correct[b][rows] - data.correct[FULL][rows] for b in EXITS])

    def best(feasible, primary, secondary):
        if not feasible.any():
            raise ValueError('No feasible inner operating point')
        winners = feasible & (primary == primary[feasible].max())
        winners &= secondary == secondary[winners].max()
        i, j = np.argwhere(winners)[0]
        return [float(grid[i]), float(grid[j])]

    return {
        'savings': best(saved >= SAVINGS * lengths.sum(), delta, saved),
        'quality': best(delta >= -0.01 * len(lengths), saved, delta),
    }


def choose_stops(risks, limits):
    accepted = (risks <= limits) & (np.asarray(limits) > 0)
    return np.select(accepted.T, EXITS, default=FULL)


def cross_fit(data, prompt):
    n = len(data.length)
    predictions = np.full((n, 2), np.inf)
    baseline = np.zeros_like(predictions)
    stops = {goal: np.full(n, FULL) for goal in ('savings', 'quality')}
    fold_id = np.full(len(data.ids), -1)
    choices = []
    outer = KFold(5, shuffle=True, random_state=SEED)
    for fold, (train, test) in enumerate(outer.split(data.ids)):
        partitions = KFold(3, shuffle=True, random_state=SEED + fold)
        inner = [(train[a], train[b]) for a, b in partitions.split(train)]
        risks, prevalence = fold_risks(data, train, test, inner, prompt)
        limits = select_limits(data, np.isin(data.questions, train), risks)
        rows = np.isin(data.questions, test)
        fold_id[test] = fold
        predictions[rows] = risks[rows]
        baseline[rows] = [prevalence[b] for b in EXITS]
        for goal, pair in limits.items():
            stops[goal][rows] = choose_stops(risks[rows], pair)
        choices.append(dict(fold=fold, limits=limits, training_loss_rates=prevalence))
    if (fold_id < 0).any():
        raise ValueError('Missing test fold')
    return predictions, baseline, stops, fold_id, choices


def reliability(data, predictions, baseline):
    """Measure discrimination within checkpoints, before either policy filters them."""
    report = {}
    for j, budget in enumerate(EXITS):
        mask = data.eligible(budget)
        y = data.correct[FULL][mask] > data.correct[budget][mask]
        risk = predictions[mask, j]
        bins = []
        edges = [0, .05, .10, .20, .40, 1.01]
        for low, high in zip(edges, edges[1:]):
            group = (risk >= low) & (risk < high)
            if group.any():
                bins.append(dict(min_risk=low, count=int(group.sum()),
                                 predicted=float(risk[group].mean()), observed=float(y[group].mean())))
        report[budget] = dict(agreements=len(y), corrections=int(y.sum()),
                              auc=float(roc_auc_score(y, risk)),
                              brier=float(brier_score_loss(y, risk)),
                              prevalence_brier=float(brier_score_loss(y, baseline[mask, j])),
                              bins=bins)
    return report


def hindsight(data):
    """Give each trace the most favorable available grade and earliest possible exit."""
    earliest = data.length.copy()
    can_succeed = data.correct[FULL].astype(bool)
    first_correct = np.where(can_succeed, data.length, FULL + 1)
    for budget in EXITS:
        eligible = data.eligible(budget)
        right = eligible & (data.correct[budget] == 1)
        earliest[eligible] = np.minimum(earliest[eligible], budget)
        first_correct[right] = np.minimum(first_correct[right], budget)
        can_succeed |= right
    # Preserve every attainable success, then trade away the most expensive successes
    # within the pooled point-estimate margin. Each sacrifice costs exactly one answer.
    required = int(data.correct[FULL].sum()) - math.floor(MARGIN * len(earliest))
    extra = np.sort((first_correct - earliest)[can_succeed])
    min_thinking = int(earliest.sum() + extra[:required].sum())
    return dict(max_correct=int(can_succeed.sum()), min_thinking=int(earliest.sum()),
                correct_per_1000_upper_bound=float(1000 * can_succeed.sum() / earliest.sum()),
                min_correct_at_margin=required, min_thinking_at_margin=min_thinking,
                max_savings_at_margin=float(1 - min_thinking / data.length.sum()))


def summarize(data, policies):
    n = len(data.length)
    fixed = {f'fixed_{b}': data.cost(np.full(n, b), probing=False) for b in BUDGETS}
    reference = fixed[f'fixed_{FULL}']
    arms = {**fixed, **{name: data.cost(stops) for name, stops in policies.items()}}
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    weights = rng.multinomial(len(data.ids), np.full(len(data.ids), 1 / len(data.ids)), size=10000)
    totals = {}
    for name, values in arms.items():
        by_question = values.reshape(len(data.ids), REPEATS, 3).sum(axis=1)
        totals[name] = np.vstack([by_question.sum(axis=0), weights @ by_question])

    def interval(values):
        return dict(value=float(values[0]), ci95=np.quantile(values[1:], [.025, .975]).tolist())

    correct_ref, thinking_ref, total_ref = totals[f'fixed_{FULL}'].T
    direct, _, direct_tokens = totals['fixed_0'].T
    results = {}
    for name, aggregate in totals.items():
        correct, thinking, tokens = aggregate.T
        efficiency = 1000 * correct / tokens
        row = dict(correct=int(correct[0]), thinking=int(thinking[0]), generated=int(tokens[0]),
                   accuracy=interval(correct / n), accuracy_gap=interval((correct - correct_ref) / n),
                   thinking_saved=interval(1 - thinking / thinking_ref),
                   output_saved=interval(1 - tokens / total_ref),
                   correct_per_1000=interval(efficiency),
                   efficiency_gap_vs_direct=interval(efficiency - 1000 * direct / direct_tokens))
        if name in policies:
            diff = arms[name][:, 0] - reference[:, 0]
            row.update(lost=int((diff < 0).sum()), gained=int((diff > 0).sum()),
                       exits={b: int((policies[name] == b).sum()) for b in EXITS})
            row['criteria'] = dict(thinking=row['thinking_saved']['value'] >= SAVINGS,
                                   quality=row['accuracy_gap']['ci95'][0] >= -MARGIN,
                                   efficiency=row['efficiency_gap_vs_direct']['value'] >= 0)
            row['qualifies'] = all(row['criteria'].values())
        results[name] = row
    return results


def write_scores(path, data, folds, predictions, policies):
    """Save the held-out probabilities and decisions with reproducible gzip headers."""
    with path.open('xb') as raw, gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(['question', 'trace', 'fold', *predictions, *policies])
            for i, q in enumerate(data.questions):
                risks = [float(r[i]) if np.isfinite(r[i]) else '' for r in predictions.values()]
                writer.writerow([data.ids[q], i % REPEATS, folds[q], *risks,
                                 *(policy[i] for policy in policies.values())])


def run(output, hidden=None):
    if output.exists():
        raise FileExistsError(f'Use a fresh output directory: {output}')
    data, prompt, sources = load_inputs(hidden)
    early, late = (data.eligible(b) for b in EXITS)
    policies = {
        'adjacent': np.select([early, late], EXITS, default=FULL),
        'late_pair': np.where(late, 1024, FULL),
        'triple': np.where(early & late, 1024, FULL),
    }
    predictions = {}
    models = {}
    inputs = {'prefix': None}
    if prompt is not None:
        inputs['augmented'] = prompt
    for name, vectors in inputs.items():
        print(f'Fitting {name} on question-disjoint folds', flush=True)
        risk, baseline, stops, folds, choices = cross_fit(data, vectors)
        models[name] = dict(folds=choices, checkpoints=reliability(data, risk, baseline))
        for j, checkpoint in enumerate(EXITS):
            predictions[f'{name}_risk_{checkpoint}'] = risk[:, j]
        policies.update({f'{name}_{goal}': values for goal, values in stops.items()})
    report = dict(questions=len(data.ids), traces=len(data.length), split_seed=SEED,
                  bootstrap_seed=BOOTSTRAP_SEED, bootstrap_draws=10000, models=models,
                  arms=summarize(data, policies), hindsight=hindsight(data),
                  sources=dict(rollouts_v2=sources, hidden=digest(hidden) if hidden else None,
                               design=digest(DESIGN), code=digest(Path(__file__)),
                               loader=digest(PIPELINE / 'evaluation_data.py')),
                  versions=dict(python=platform.python_version(), numpy=np.__version__,
                                scipy=scipy.__version__, sklearn=sklearn.__version__))
    output.mkdir(parents=True)
    scores = output / 'held-out.csv.gz'
    write_scores(scores, data, folds, predictions, policies)
    report['held_out_sha256'] = digest(scores)
    (output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    for name, row in report['arms'].items():
        print(name, row['correct'], row['generated'], row.get('criteria', ''))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='New directory for results and held-out scores')
    parser.add_argument('--hidden', type=Path, help='Include the archived December 2 layer-28 prompt features')
    args = parser.parse_args()
    run(args.output, args.hidden)
