"""Screen a fixed one-third prompt ranking with earlier paired live budget measurements."""
import argparse
import csv
from pathlib import Path

import numpy as np

from controller_study import read, sha, write
from screen_prompt_routing import fit_scores


def freeze(cohort_file, problems, rollouts, destination):
    cohort = read(cohort_file)
    train_ids = sorted(cohort['excluded_ids'])
    panels = cohort['panels']
    test_ids = [q for panel in panels for q in panel]
    if len(train_ids) != 331 or len(set(train_ids + test_ids)) != 493 or [len(p) for p in panels] != [54]*3:
        raise ValueError('Historical training and evaluation cohort mismatch')
    train = set(train_ids)
    texts = {p['unique_id']: p['problem'] for p in read(problems)}
    ids = train_ids + test_ids
    normalized = lambda s: ' '.join(s.casefold().split())
    if {normalized(texts[q]) for q in train} & {normalized(texts[q]) for q in test_ids}:
        raise ValueError('Training and held-out evaluation share normalized text')
    inputs = sorted(rollouts.glob('chunk_*.json'))
    data = {r['id']: r['samples'] for path in inputs for r in read(path) if r['id'] in train}
    if data.keys() != train or any(len(v) != 16 for v in data.values()):
        raise ValueError('Incomplete historical training generations')
    successes, tokens = (np.full((len(ids), 2), np.nan) for _ in range(2))
    for i, q in enumerate(train_ids):
        for a, cap in enumerate((2048, 1536)):
            successes[i, a] = sum(s['fin'] and s['ok'] and s['ft'] <= cap for s in data[q]) / 16
            tokens[i, a] = sum(min(cap, s['ft']) for s in data[q]) / 16
    fit = np.arange(len(train_ids))
    predict = np.arange(len(train_ids), len(ids))
    price, scores = fit_scores([texts[q] for q in ids], successes, tokens, fit, predict)
    if not np.isfinite(scores).all():
        raise ValueError('Missing prompt score')
    by_id = dict(zip(test_ids, map(float, scores)))
    rows = []
    for i, panel in enumerate(panels, start=1):
        ranking = sorted(panel, key=lambda q: (-by_id[q], q))
        rows.extend(dict(question=q, panel=i, predicted_benefit=by_id[q], rank=j, shorten=j <= 18)
                    for j, q in enumerate(ranking, start=1))
    write(destination, dict(assignments=rows, training_questions=train_ids, token_price=price,
                            cohort_sha256=sha(cohort_file), problems_sha256=sha(problems),
                            code_sha256=sha(Path(__file__)), model_sha256=sha(Path(__file__).with_name('screen_prompt_routing.py')),
                            generation_inputs={p.name: sha(p) for p in inputs}))


def measures(data):
    accuracy = data[..., 1] / data[..., 0]
    efficiency = data[..., 1] / data[..., 2]
    return dict(relative_efficiency=efficiency[..., 0] / efficiency[..., 1] - 1,
                timely_accuracy_gap=accuracy[..., 0] - accuracy[..., 1],
                tokens_saved=1 - data[..., 0, 3] / data[..., 1, 3])


def score(assignments, target_file):
    picks = read(assignments)['assignments']
    with target_file.open() as f:
        records = list(csv.DictReader(f))
    lookup = {(r['question'], int(r['seed']), r['arm']): r for r in records}
    if len(lookup) != len(records) or len(records) != 648 or {r['question'] for r in records} != {q['question'] for q in picks}:
        raise ValueError('Live outcome denominator mismatch')
    rng = np.random.default_rng(20261235)
    observed = np.zeros((2, 4))
    sampled = np.zeros((10_000, 2, 4))
    for panel in (1, 2, 3):
        block = [q for q in picks if q['panel'] == panel]
        seeds = sorted({int(r['seed']) for r in records if int(r['panel']) == panel})
        if len(block) != 54 or sum(q['shorten'] for q in block) != 18 or len(seeds) != 2:
            raise ValueError('Wrong panel size, cap share or repeat count')
        values = np.zeros((len(block), 2, 4))
        for i, q in enumerate(block):
            for seed in seeds:
                pair = [lookup[q['question'], seed, arm] for arm in ('1:0', 'midpoint-cap')]
                if any(int(r['panel']) != panel for r in pair):
                    raise ValueError('An offer changed panel')
                outcomes = np.array([[1, int(r['timely']), float(r['gpu_s']), int(r['tokens'])] for r in pair])
                values[i, 0] += outcomes[int(q['shorten'])]
                values[i, 1] += (2 * outcomes[0] + outcomes[1]) / 3
        observed += values.sum(axis=0)
        weights = rng.multinomial(54, np.full(54, 1/54), size=len(sampled))
        sampled += (weights @ values.reshape(54, -1)).reshape(sampled.shape)
    pts, boot = measures(observed), measures(sampled)
    effects = {k: dict(value=float(v), ci95=np.quantile(boot[k], [.025, .975]).tolist()) for k, v in pts.items()}
    totals = {arm: dict(zip(('offers', 'timely', 'gpu_s', 'tokens'), row.tolist())) for arm, row in zip(('prompt', 'uniform'), observed)}
    return dict(questions=len(picks), paired_offers=int(observed[0, 0]), short_assignments=108, totals=totals, effects=effects,
                warrants_live_test=effects['relative_efficiency']['ci95'][0] > 0 and effects['timely_accuracy_gap']['ci95'][0] >= -.02,
                assignments_sha256=sha(assignments), paired_live_targets_sha256=sha(target_file), script_sha256=sha(Path(__file__)))


def report(r):
    lines = ['# Historical screen of prompt-based token budgets', '',
             'A prompt-only model trained on 331 earlier questions selected which 18 of 54 questions in each held-out panel would receive '
             'a 1,536-token cap. The evaluation paired outcomes from fixed 1,536- and 2,048-token cells for 162 different questions '
             'and two serving repeats. Both the model and the uniform comparator shortened exactly one third of each batch.', '',
             '| Prompt ranking versus equal-share random assignment | Difference | Paired 95% interval |',
             '|---|---:|---:|']
    for k, label in [('relative_efficiency', 'Timely correct per attributed GPU-second (%)'),
                     ('timely_accuracy_gap', 'Timely accuracy (points)'), ('tokens_saved', 'Target tokens saved (%)')]:
        v = r['effects'][k]
        lo, hi = v['ci95']
        lines.append(f'| {label} | {100*v["value"]:+.2f} | [{100*lo:+.2f}, {100*hi:+.2f}] |')
    decision = 'met' if r['warrants_live_test'] else 'missed'
    lines.extend(['', f'The ranking {decision} the prespecified criteria for a live test. '
                  'The random comparison uses expected totals over equal-share assignments. The intervals resample questions within panels '
                  'with both repeats together. Recombining fixed-cell outcomes leaves the effects on later arrivals and whole-server goodput unmeasured.',
                  '', '[Screen design](prompt-screen-design.md) · [Frozen assignments](prompt-assignments.json) · [Estimates](prompt-screen.json)'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    fit = sub.add_parser('freeze')
    evaluate = sub.add_parser('score')
    for arg in ('cohort', 'problems', 'rollouts', 'assignments'):
        fit.add_argument('--' + arg, type=Path, required=True)
    for arg in ('assignments', 'targets', 'output', 'report'):
        evaluate.add_argument('--' + arg, type=Path, required=True)
    a = parser.parse_args()
    if a.command == 'freeze':
        freeze(a.cohort, a.problems, a.rollouts, a.assignments)
    else:
        result = score(a.assignments, a.targets)
        write(a.output, result)
        a.report.write_text(report(result))
