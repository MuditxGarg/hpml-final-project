"""Check fixed-action replay predictions against the two live load-blind mixtures."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np


def totals(array):
    timely, seconds = array.sum(axis=0)
    return dict(timely_correct=int(timely), attributed_gpu_s=float(seconds),
                efficiency=float(timely / seconds) if seconds else None)


def compare(scored):
    fixed = {}
    mixtures = defaultdict(dict)
    for line in scored.splitlines():
        row = json.loads(line)
        if row['rate'] != 'square':
            continue
        pair = row['seed'], row['question']
        if row['policy'] is None:
            key = (*pair, f"{row['n']}:{row['budget']}")
            if key in fixed:
                raise ValueError('Duplicate fixed measurement')
            fixed[key] = row
        elif row['policy'] in ('mix-kv-ladder', 'mix-two-action-kv'):
            group = mixtures[row['policy']]
            if pair in group:
                raise ValueError('Duplicate mixture measurement')
            group[pair] = row
    if len(mixtures) != 2 or len({frozenset(g) for g in mixtures.values()}) != 1:
        raise ValueError('A complete matched comparison requires both mixtures on the same arrivals')
    output = {}
    for name, live_rows in sorted(mixtures.items()):
        keys = sorted(live_rows)
        questions = sorted({q for s, q in keys})
        seeds = sorted({s for s, q in keys})
        if len(keys) != len(questions) * len(seeds):
            raise ValueError('Incomplete question-by-seed matrix')
        predicted, observed = [], []
        unobserved_action = []
        for seed, question in keys:
            live = live_rows[seed, question]
            chosen = live['chosen']
            if chosen is None:
                unobserved_action.append([seed, question])
                continue
            other = fixed[seed, question, chosen]
            if live.get('phase') != other.get('phase') or live['job'] != 1 or other['job'] != 1:
                raise ValueError('Mismatched phases or job denominators')
            predicted.append([other['correct_loose'], other['gpu_s']])
            observed.append([live['correct_loose'], live['gpu_s']])
        if unobserved_action:
            output[name] = dict(status='unavailable', missing_choices=unobserved_action, jobs=len(keys))
            continue
        # Each seed has the same questions in sorted order.
        pred = np.asarray(predicted).reshape(len(seeds), len(questions), 2)
        obs = np.asarray(observed).reshape(pred.shape)
        pred_summary = totals(pred.sum(axis=0))
        obs_summary = totals(obs.sum(axis=0))
        sampled = np.random.default_rng(20261202).integers(len(questions), size=(2000, len(questions)))
        pred_draws = pred.sum(axis=0)[sampled].sum(axis=1)
        obs_draws = obs.sum(axis=0)[sampled].sum(axis=1)
        draws = pred_draws[:, 0]/pred_draws[:, 1] - obs_draws[:, 0]/obs_draws[:, 1]
        output[name] = dict(status='complete', jobs=len(keys), questions=len(questions), seeds=seeds,
                            fixed_action_replay=pred_summary, live_mixture=obs_summary,
                            efficiency_overestimate=pred_summary['efficiency'] - obs_summary['efficiency'],
                            efficiency_overestimate_ci95=np.quantile(draws, [.025, .975]).tolist(),
                            per_seed={s: dict(fixed_action_replay=totals(pred[i]), live_mixture=totals(obs[i]))
                                      for i, s in enumerate(seeds)})
    return dict(comparisons=output, scored_sha256=hashlib.sha256(scored).hexdigest(),
                method='Use the actual deterministic mixture choice for every question and seed. Take timely '
                       'correctness and attributed cost from the matching fixed-action cell. Compare these sums '
                       'and their ratio with the live mixture. Pointwise intervals resample paired questions, '
                       'keeping the seeds together.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scored', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = compare(args.scored.read_bytes())
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    for name, row in result['comparisons'].items():
        print(name, row['status'], row.get('efficiency_overestimate'), row.get('efficiency_overestimate_ci95'))
