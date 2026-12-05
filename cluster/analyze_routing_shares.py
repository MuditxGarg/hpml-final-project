"""Compare the controller's observed depth assignments with equal-share allocations using fixed-cell replay."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

from screen_answer_fallback import paired_jobs


def analyze(path):
    raw = path.read_bytes()
    records = [json.loads(line) for line in raw.splitlines()]
    fixed = {(a['seed'], a['question']): (a, b) for a, b in paired_jobs(records, 'square')}
    controller = [r for r in records if r['policy'] == 'two-action-kv' and r['rate'] == 'square']
    live = {(r['seed'], r['question']): r for r in controller}
    seeds = sorted({s for s, q in fixed})
    questions = sorted({q for s, q in fixed})
    if len(live) != len(controller) or live.keys() != fixed.keys() or len(live) != len(seeds)*len(questions):
        raise ValueError('A complete cheap, deep and controller record is required for each question and seed')
    result = dict(questions=len(questions), seeds=seeds, jobs=len(live), source_sha256=hashlib.sha256(raw).hexdigest())
    missing = [key for key, v in live.items() if v['chosen'] is None]
    if missing:
        return dict(result, status='unavailable', missing_choices=missing)
    data, shares = [], {}
    for s in seeds:
        groups, choices, cheap, deep, measured = [], [], [], [], []
        for q in questions:
            r = live[s, q]
            a, b = fixed[s, q]
            if (r['job'] != 1 or r['phase'] != a['phase'] or r['phase_rate'] not in ('light', 'contended')
                    or r['phase_rate'] != a['phase_rate'] or r['chosen'] not in ('1:0', '1:2048')):
                raise ValueError('Mismatched denominator, phase or controller assignment')
            groups.append(r['phase_rate'])
            choices.append(r['chosen'] == '1:2048')
            for values, row in ((cheap, a), (deep, b), (measured, r)):
                values.append([row['correct_loose'], row['gpu_s']])
        counts = Counter(zip(groups, choices))
        shares[s] = {phase: dict(jobs=groups.count(phase), depth=counts[phase, True]) for phase in ('light', 'contended')}
        data.append(tuple(map(np.asarray, (groups, choices, cheap, deep, measured))))

    estimates = estimate_equal_share(data, len(questions))
    if estimates is None:
        return dict(result, status='unavailable', reason='A ratio has zero attributed cost')
    metrics, gaps = estimates
    return dict(result, status='complete', depth_by_seed_and_phase=shares, totals=metrics, replay_minus=gaps,
                method='Replay actual two-action decisions using fixed-cell outcomes and token-attributed costs. Uniform allocation '
                       'has the same depth count per seed. Within-phase allocation also matches the depth count in light and '
                       'contended arrivals separately. Ratios use expected totals. Question resamples preserve serving repeats '
                       'and recompute the matched shares on every draw. Controller live uses directly served measurements.',
                scope='Exploratory analysis added after the first serving seed. Replaying fixed cells does not capture changed '
                      'server state, interaction among requests or a deployable future mixture chosen in advance.')


def estimate_equal_share(data, question_count):
    """Compare selected and uniform assignments in matched fixed cells, resampling questions across all serving seeds."""
    names = ('controller_replay', 'uniform', 'within_phase', 'controller_live')
    def totals(draws):
        values = {name: np.zeros((len(draws), 2)) for name in names}
        for groups, choices, standard, candidate, measured in data:
            a, b, selected = standard[draws], candidate[draws], choices[draws]
            values['controller_live'] += measured[draws].sum(axis=1)
            values['controller_replay'] += np.where(selected[..., None], b, a).sum(axis=1)
            values['uniform'] += a.sum(axis=1) + selected.mean(axis=1)[:, None] * (b - a).sum(axis=1)
            for phase in ('light', 'contended'):
                mask = groups[draws] == phase
                n = mask.sum(axis=1)
                p = np.divide((selected & mask).sum(axis=1), n, out=np.zeros(len(n)), where=n > 0)
                values['within_phase'] += (mask[..., None] * a).sum(axis=1) + p[:, None] * (mask[..., None] * (b-a)).sum(axis=1)
        return values

    point = totals(np.arange(question_count)[None, :])
    draws = np.random.default_rng(20261202).integers(question_count, size=(2000, question_count))
    sampled = totals(draws)
    if any(np.any(t[:, 1] <= 0) for t in sampled.values()) or any(t[0, 1] <= 0 for t in point.values()):
        return None
    metrics = {k: dict(timely_correct=float(t[0, 0]), attributed_gpu_s=float(t[0, 1]),
                       efficiency=float(t[0, 0]/t[0, 1])) for k, t in point.items()}
    gaps = {}
    for name in names[1:]:
        first, second = sampled['controller_replay'], sampled[name]
        gap = first[:, 0]/first[:, 1] - second[:, 0]/second[:, 1]
        gaps[name] = dict(efficiency=metrics['controller_replay']['efficiency'] - metrics[name]['efficiency'],
                          efficiency_ci95=np.quantile(gap, [.025, .975]).tolist(),
                          timely_count=metrics['controller_replay']['timely_correct'] - metrics[name]['timely_correct'])
    return metrics, gaps


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scored', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = analyze(args.scored)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(result['status'], result.get('replay_minus', {}))
