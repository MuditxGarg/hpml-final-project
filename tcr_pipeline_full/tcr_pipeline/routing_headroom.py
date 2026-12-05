"""How much could any per-question or per-load controller gain over the best fixed action? Reads scored runs and labels only.

Three ceilings, each on correct within the loose target (or label accuracy for the predictor check):
  same-seed oracle  per question and seed, the best of the fixed actions on that same seed. Optimistic: it also picks
                    up sampling luck, because each action is one random draw.
  cross-seed        per question, the action chosen from the question's other seeds, scored on the held-out seed. This
                    is what a perfect per-question difficulty predictor could reach, without the luck of the held-out draw.
  predictors        from the 16-trace labels: send a share of the cohort to depth, ranked by a run-time score (the
                    out-of-fold probe, prompt length, random), and the rest to (1,0); accuracy from the label rates.

    python routing_headroom.py --scored GPU RUN_DIR ... [--labels ROLLOUT_DIR --probe OOF.npz --plan PLAN.json] --output OUT.json
"""
import argparse
import glob
import json
import random
from collections import defaultdict
from pathlib import Path

FIXED = ('1:0', '4:0', '1:2048')
METRIC = 'correct_loose'


def entry(record):
    return record.get('policy') or f"{record['n']}:{record['budget']}"


def outcomes(records, rate, entries=FIXED):
    """{question: {seed: {entry: 0/1}}} for one rate, keeping only (question, seed) pairs that have every entry."""
    table = defaultdict(lambda: defaultdict(dict))
    for r in records:
        if r['rate'] == rate and entry(r) in entries:
            table[r['question']][r['seed']][entry(r)] = r[METRIC]
    return {q: {s: v for s, v in seeds.items() if len(v) == len(entries)} for q, seeds in table.items()}


def ceilings(records, rate):
    table = outcomes(records, rate)
    jobs = [(q, s) for q in table for s in table[q]]
    if not jobs:
        return None
    mean = {a: sum(table[q][s][a] for q, s in jobs) / len(jobs) for a in FIXED}
    best = max(FIXED, key=lambda a: (mean[a], -FIXED.index(a)))
    same_seed = sum(max(table[q][s].values()) for q, s in jobs) / len(jobs)
    cross, counted = 0, 0
    for q, s in jobs:
        others = [o for o in table[q] if o != s]
        if not others:
            continue
        score = {a: sum(table[q][o][a] for o in others) for a in FIXED}
        top = max(score.values())
        pick = best if score[best] == top else next(a for a in FIXED if score[a] == top)  # ties go to the best fixed action
        cross += table[q][s][pick]
        counted += 1
    return dict(rate=rate, jobs=len(jobs), fixed=mean, best_fixed=best, best_fixed_value=mean[best],
                same_seed_oracle=same_seed, cross_seed=cross / counted if counted else None, cross_seed_jobs=counted)


def label_rates(rollout_dir, budgets=('0', '2048')):
    """Per question: share of the 16 traces correct at each budget, and the prompt length."""
    out = {}
    for path in sorted(glob.glob(str(Path(rollout_dir) / '*.json'))):
        for item in json.loads(Path(path).read_text()):
            traces = item['traces']
            out[item['id']] = dict(prompt_tokens=item['prompt_tokens'],
                                   **{b: sum(t['b'][b]['ok'] for t in traces) / len(traces) for b in budgets})
    return out


def route(rates, scores, share):
    """Accuracy when the top `share` of questions by score think (budget 2048) and the rest answer at budget 0."""
    ids = sorted(rates, key=lambda q: -scores[q])
    k = round(share * len(ids))
    return sum(rates[q]['2048'] if i < k else rates[q]['0'] for i, q in enumerate(ids)) / len(ids)


def predictors(rates, probe, shares=(.25, .5, .75), draws=200, seed=20261202):
    rng = random.Random(seed)
    rows = []
    for share in shares:
        random_mean = sum(route(rates, {q: rng.random() for q in rates}, share) for _ in range(draws)) / draws
        row = dict(share=share, random=random_mean,
                   prompt_length=route(rates, {q: rates[q]['prompt_tokens'] for q in rates}, share),
                   oracle=route(rates, {q: rates[q]['2048'] - rates[q]['0'] for q in rates}, share))
        if probe:
            row['probe'] = route(rates, probe, share)
        rows.append(row)
    return dict(questions=len(rates), all_fast=sum(r['0'] for r in rates.values()) / len(rates),
                all_depth=sum(r['2048'] for r in rates.values()) / len(rates), routing=rows)


def probe_gain(path):
    """Out-of-fold probe: predicted accuracy at budget 2048 minus at budget 0, per question."""
    import numpy as np
    data = np.load(path, allow_pickle=True)
    budgets = [int(b) for b in data['budgets']]
    hi, lo = budgets.index(2048), budgets.index(0)
    return {str(q): float(p[hi] - p[lo]) for q, p in zip(data['ids'], data['pred'])}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--scored', nargs=2, action='append', default=[], metavar=('NAME', 'RUN_DIR'))
    p.add_argument('--labels', help='directory of label rollout chunks (rollouts_v2)')
    p.add_argument('--probe', help='out-of-fold probe predictions (oof_pred.npz)')
    p.add_argument('--plan', help='plan.json of the cohort; restricts the predictor check to its questions')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    result = dict(metric=METRIC, runs=[])
    for name, run in args.scored:
        records = [json.loads(line) for line in (Path(run) / 'scored.jsonl').read_text().splitlines()]
        result['runs'].append(dict(name=name, run=Path(run).name, rates=[c for c in (ceilings(records, r) for r in ('light', 'contended')) if c]))
    if args.labels:
        rates = label_rates(args.labels)
        if args.plan:
            keep = {q.get('id', q.get('question_id')) for q in json.loads(Path(args.plan).read_text())['questions']}
            rates = {q: v for q, v in rates.items() if q in keep}
        probe = probe_gain(args.probe) if args.probe else None
        result['predictors'] = predictors(rates, {q: probe[q] for q in rates} if probe else None)
    out = Path(args.output)
    if out.exists():
        raise SystemExit(f'{out} exists; results are never overwritten')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + '\n')
    for run in result['runs']:
        for c in run['rates']:
            print(f"{run['name']:8} {c['rate']:9} best fixed {c['best_fixed']} {c['best_fixed_value']:.3f}  "
                  f"cross-seed {c['cross_seed'] if c['cross_seed'] is None else round(c['cross_seed'], 3)}  "
                  f"same-seed oracle {c['same_seed_oracle']:.3f}")
    if 'predictors' in result:
        for row in result['predictors']['routing']:
            print('depth share', row['share'], {k: round(v, 3) for k, v in row.items() if k != 'share'})


if __name__ == '__main__':
    main()
