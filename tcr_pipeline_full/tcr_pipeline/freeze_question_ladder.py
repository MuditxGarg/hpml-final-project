"""Freeze the question-aware ladder (controller v2) and its controls before any test run.

The ladder keeps the frozen KV limits of `kv-ladder` and adds one question condition: depth or width only for questions
whose out-of-fold probe estimate of the gain from thinking is at least a threshold; every other question gets (1,0).

The threshold comes from questions OUTSIDE the test cohort only (the tuning set): the smallest depth share, on a grid,
whose label accuracy (depth for the top share by probe score, (1,0) for the rest) is within `--tolerance` of all-depth
accuracy. The threshold is the probe score at that share in the tuning set.

Written beside it, from the same freeze:
  qkv-ladder-random  the same rules with random question flags, flagging exactly as many cohort questions as the probe
                     does, so a live test can tell the probe's contribution from that of answering some questions fast;
  kv-ladder and the mixture, copied unchanged from the given policies file.

    python freeze_question_ladder.py --labels ROLLOUTS --probe OOF.npz --plan PLAN.json --base-policies POLICIES.json --output DIR
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

import routing_headroom as rh

GRID = (.2, .3, .4, .5, .6, .7, .8)


def tuning_threshold(rates, scores, tolerance, grid=GRID):
    """(share, threshold, table) by the rule in the module docstring."""
    ranked = sorted(rates, key=lambda q: -scores[q])
    all_depth = sum(rates[q]['2048'] for q in rates) / len(rates)
    table = []
    for share in grid:
        k = round(share * len(ranked))
        table.append(dict(share=share, accuracy=rh.route(rates, scores, share), threshold=scores[ranked[k - 1]]))
    chosen = next((row for row in table if row['accuracy'] >= all_depth - tolerance), table[-1])
    return chosen['share'], chosen['threshold'], dict(all_depth=all_depth, all_fast=sum(rates[q]['0'] for q in rates) / len(rates), grid=table)


def ladder(name, scores, threshold, base):
    rules = [dict(r, score_at_least=threshold) for r in base['rules']]
    return dict(kind='threshold', name=name, fallback=base['fallback'], rules=rules, scores=scores)


def random_flags(cohort, flagged, seed):
    """Scores 1 for exactly `flagged` cohort questions drawn at random, 0 for the rest."""
    chosen = set(random.Random(seed).sample(sorted(cohort), flagged))
    return {q: 1. if q in chosen else 0. for q in sorted(cohort)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--labels', required=True)
    p.add_argument('--probe', required=True)
    p.add_argument('--plan', required=True, help='plan.json of the test cohort; its questions are excluded from tuning')
    p.add_argument('--base-policies', required=True, help='policies.json holding the frozen kv-ladder (and mixture)')
    p.add_argument('--base-name', default='kv-ladder')
    p.add_argument('--tolerance', type=float, default=.01)
    p.add_argument('--random-seed', type=int, default=20261202)
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    cohort = {q.get('id', q.get('question_id')) for q in json.loads(Path(args.plan).read_text())['questions']}
    rates, probe = rh.label_rates(args.labels), rh.probe_gain(args.probe)
    tune = {q: v for q, v in rates.items() if q not in cohort and q in probe}
    share, threshold, table = tuning_threshold(tune, {q: probe[q] for q in tune}, args.tolerance)
    base_specs = json.loads(Path(args.base_policies).read_text())
    base = next(s for s in base_specs if s['name'] == args.base_name)
    cohort_scores = {q: probe[q] for q in sorted(cohort) if q in probe}
    flagged = sum(v >= threshold for v in cohort_scores.values())
    policies = [ladder('qkv-ladder', cohort_scores, threshold, base),
                ladder('qkv-ladder-random', random_flags(cohort_scores, flagged, args.random_seed), 1., base)] + base_specs
    import load_policy
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'policies.json').write_text(json.dumps(policies, indent=2) + '\n')
    load_policy.load_policies(out / 'policies.json')  # reject a malformed result
    digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
    (out / 'freeze.json').write_text(json.dumps(dict(
        rule=f'smallest depth share on {list(GRID)} of the tuning questions whose label accuracy is within {args.tolerance} of all-depth; '
             'threshold = probe score at that share; tuning questions exclude the test cohort',
        tuning_questions=len(tune), chosen_share=share, threshold=threshold, tuning=table,
        cohort_questions=len(cohort_scores), cohort_flagged=flagged, random_seed=args.random_seed,
        base_policy=args.base_name, arguments=vars(args),
        sources=dict(plan=digest(args.plan), probe=digest(args.probe), base_policies=digest(args.base_policies)),
        caveat='test only on seeds and runs not used to build the labels, the probe or the KV limits'), indent=2) + '\n')
    print(f'share {share} threshold {threshold:.4f} cohort flagged {flagged}/{len(cohort_scores)} -> {out / "policies.json"}')


if __name__ == '__main__':
    main()
