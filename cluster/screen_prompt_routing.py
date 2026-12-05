"""Freeze a prompt-only depth assignment and screen it using paired fixed-action cells."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import math
import sys

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold
from sklearn.pipeline import make_pipeline

from screen_answer_fallback import paired_jobs

PIPELINE = Path(__file__).resolve().parents[1] / 'tcr_pipeline_full/tcr_pipeline'
sys.path.insert(0, str(PIPELINE))
from evaluation_data import load_data


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fit_scores(text, successes, tokens, fit, predict):
    # One unit of historical cheap-answer efficiency prices each extra token.
    price = successes[fit, 0].sum() / tokens[fit, 0].sum()
    extra_correct = successes[fit, 1] - successes[fit, 0]
    extra_tokens = tokens[fit, 1] - tokens[fit, 0]
    net_benefit = extra_correct - price * extra_tokens
    model = make_pipeline(TfidfVectorizer(analyzer='char', ngram_range=(3, 5), min_df=3,
                                          max_features=20000, sublinear_tf=True),
                          Ridge(alpha=1.0, solver='lsqr'))
    model.fit([text[i] for i in fit], net_benefit)
    return float(price), model.predict([text[i] for i in predict])


def select(indices, scores, ids):
    ranked = sorted(zip(indices, scores), key=lambda pair: (-pair[1], ids[pair[0]]))
    return {i for i, score in ranked[:math.ceil(len(indices) / 10)]}


def freeze(study_path, destination):
    study = read(study_path)
    cohort = read(Path(study['bundle']) / 'cohort/plan.json')
    test_ids = {r['id'] for r in cohort['questions']}
    excluded = test_ids | set(cohort['excluded_ids'])
    problems = Path(study['assets']) / 'math500.json'
    by_id = {r['unique_id']: r['problem'] for r in read(problems)}
    data = load_data(PIPELINE / 'tcr_results/main', widths=(1,), budgets=(0, 2048), cap=2048)
    if set(data.ids) != set(by_id) or data.actions != [(1, 0), (1, 2048)]:
        raise ValueError('Mismatched question IDs or action definitions')
    text = [by_id[q] for q in data.ids]
    train = np.array([i for i, q in enumerate(data.ids) if q not in excluded])
    test = np.array([i for i, q in enumerate(data.ids) if q in test_ids])
    if (len(train), len(test), len(excluded - test_ids)) != (375, 75, 50):
        raise ValueError('Expected 375 training, 75 evaluation and 50 development questions')
    # Mask every excluded question before any fitting or cross-validation.
    masked = np.array([q in excluded for q in data.ids])
    data.success[masked] = np.nan
    data.tokens[masked] = np.nan
    cv = []
    folds = KFold(n_splits=5, shuffle=True, random_state=20261202)
    for train_index, valid_index in folds.split(train):
        tr, val = train[train_index], train[valid_index]
        _, scores = fit_scores(text, data.success, data.tokens, tr, val)
        picked = select(val, scores, data.ids)
        share = len(picked) / len(val)
        for i in val:
            deep = int(i in picked)
            cv.append(dict(question=data.ids[i], selected_depth=bool(deep),
                           model_p=data.success[i, deep], model_tokens=data.tokens[i, deep],
                           cheap_p=data.success[i, 0], cheap_tokens=data.tokens[i, 0],
                           blind_p=(1 - share) * data.success[i, 0] + share * data.success[i, 1],
                           blind_tokens=(1 - share) * data.tokens[i, 0] + share * data.tokens[i, 1]))
    price, scores = fit_scores(text, data.success, data.tokens, train, test)
    if not np.all(np.isfinite(scores)):
        raise ValueError('Non-finite predictions')
    selected = select(test, scores, data.ids)
    cv_efficiency = {policy: 1000 * sum(r[policy + '_p'] for r in cv) / sum(r[policy + '_tokens'] for r in cv)
                     for policy in ('model', 'cheap', 'blind')}
    result = dict(created_utc=datetime.now(timezone.utc).isoformat(),
                  model='Character TF-IDF (3–5 grams, min_df 3, max 20000), ridge alpha 1, lsqr',
                  training_target='Deep minus cheap historical expected correctness minus the training cheap '
                                  'correct-per-token ratio times the difference in historical mean tokens.',
                  decision='Rank question texts by predicted incremental utility. Use depth for the top 10% '
                           'rounded up and cheap for the remainder. Break ties by question ID.',
                  comparison='Pair with fixed cheap and the expected totals of a uniform allocation of the same '
                             'number of deep questions. Compare ratio of expected totals and total timely answers.',
                  training_ids=[data.ids[i] for i in train], excluded_development_ids=sorted(excluded - test_ids),
                  evaluation_scores={data.ids[i]: float(score) for i, score in zip(test, scores)},
                  depth_ids=sorted(data.ids[i] for i in selected), training_cheap_correct_per_token=price,
                  training_oof=dict(questions=len(cv), folds=5, deep_selections=sum(r['selected_depth'] for r in cv),
                                    expected_correct_per_1000_tokens=cv_efficiency),
                  sources=dict(script=digest(__file__), cohort=digest(Path(study['bundle']) / 'cohort/plan.json'),
                               dataset=digest(problems), historical=data.provenance['files_sha256']))
    # Refuse overwriting an assignment after the outcome data become available.
    with destination.open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps(result['training_oof'], indent=2))


def score(assignments_path, run, destination):
    policy = read(assignments_path)
    questions = sorted(policy['evaluation_scores'])
    deep_ids = set(policy['depth_ids'])
    share = len(deep_ids) / len(questions)
    jobs = list(paired_jobs((json.loads(line) for line in (run / 'scored.jsonl').read_text().splitlines()), 'square'))
    seeds = sorted({r['seed'] for r, _ in jobs})
    expected = {(s, q) for s in seeds for q in questions}
    if expected != {(r['seed'], r['question']) for r, _ in jobs}:
        raise ValueError('Scored cells must contain all assigned questions in every seed')
    # [question, seed, policy, metric]. One bootstrap draw moves all repeats of a question together.
    values = np.empty((len(questions), len(seeds), 3, 2))
    qi = {q: i for i, q in enumerate(questions)}
    for first, second in jobs:
        q, s = first['question'], seeds.index(first['seed'])
        cheap = np.array([first['correct_loose'], first['gpu_s']])
        deep = np.array([second['correct_loose'], second['gpu_s']])
        values[qi[q], s] = [deep if q in deep_ids else cheap, cheap, (1 - share) * cheap + share * deep]
    def summarize(totals):
        return {name: dict(timely_correct=float(row[0]), attributed_gpu_s=float(row[1]),
                           efficiency=float(row[0] / row[1])) for name, row in zip(('text', 'cheap', 'blind'), totals)}
    total = summarize(values.sum(axis=(0, 1)))
    by_q = values.sum(axis=1)
    sampled = np.random.default_rng(20261202).integers(len(questions), size=(2000, len(questions)))
    draws = by_q[sampled].sum(axis=1)
    eff = draws[:, :, 0] / draws[:, :, 1]
    comparisons = {}
    for j, name in [(1, 'cheap'), (2, 'blind')]:
        comparisons[name] = dict(efficiency_gap=total['text']['efficiency'] - total[name]['efficiency'],
                                 efficiency_gap_ci95=np.quantile(eff[:, 0] - eff[:, j], [.025, .975]).tolist(),
                                 timely_count_gap=total['text']['timely_correct'] - total[name]['timely_correct'])
    result = dict(assignment_sha256=digest(assignments_path), scored_sha256=digest(run / 'scored.jsonl'),
                  questions=len(questions), depth_questions=len(deep_ids), deep_share=share, seeds=seeds,
                  totals=total, per_seed={s: summarize(values[:, j].sum(axis=0)) for j, s in enumerate(seeds)},
                  text_minus=comparisons,
                  scope='Secondary offline estimates under fixed-action cell latencies and costs. Action assignment '
                        'is fixed across seeds. The mixed workload would change server load. The uniform comparator '
                        'uses expected totals. Intervals are pointwise and paired by question.')
    destination.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps(comparisons, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    fit = sub.add_parser('freeze')
    fit.add_argument('study', type=Path)
    evaluate = sub.add_parser('score')
    evaluate.add_argument('assignments', type=Path)
    evaluate.add_argument('run', type=Path)
    for command in (fit, evaluate):
        command.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'freeze':
        freeze(args.study, args.output)
    else:
        score(args.assignments, args.run, args.output)
