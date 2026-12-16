"""Diagnostic gaps between policy and fixed cells with a dominant common action.

Default: all recorded policy choices must match the fixed action. Lowering
--min-share includes mixed-action cells, which are not identical-action repeats.
Summary files alone do not verify per-question/seed matching, prompt identity or
request timing. Policy overhead and cell-level serving conditions can differ even
at share=1. These gaps are not a pure sampling-noise estimate or evidence of
statistical equivalence. Reported intervals are inherited question bootstraps,
not repeat-run uncertainty; scanning many intervals is exploratory.

    python same_action_check.py --runs RUN [RUN ...] [--min-share 1.0] [--output check.json]

Runs are listed separately and never pooled. No pass rule is changed.
"""
import argparse
import json
from pathlib import Path

METRIC = 'correct_within_loose'


def dominant(chosen, min_share):
    """The action taken by at least `min_share` of a policy's jobs, as ((N, B), share), else None."""
    total = sum(chosen.values())
    if not total:
        return None
    action, count = max(chosen.items(), key=lambda kv: kv[1])
    if count / total < min_share:
        return None
    n, budget = action.split(':')
    return (int(n), int(budget)), count / total


def gap(differences, rate, policy, action):
    for d in differences:
        if d['rate'] != rate or d['metric'] != METRIC:
            continue
        if d['action'] == policy and d['minus'] == list(action):
            return d['value'], d['ci95'], d['questions']
        if d['minus'] == policy and d['action'] == list(action):
            return -d['value'], [-d['ci95'][1], -d['ci95'][0]], d['questions']
    return None


def check(summary, min_share):
    if not 0 < min_share <= 1:
        raise ValueError('min_share must be in (0, 1]')
    fixed = {(a['rate'], (a['n'], a['budget'])): a for a in summary['actions'] if not a.get('policy')}
    rows = []
    for entry in summary['actions']:
        found = entry.get('policy') and dominant(entry.get('chosen') or {}, min_share)
        if not found or (entry['rate'], found[0]) not in fixed:
            continue
        action, share = found
        baseline = fixed[entry['rate'], action]
        if entry.get('seeds') != baseline.get('seeds'):
            continue
        choices = sum((entry.get('chosen') or {}).values())
        if entry.get('jobs', choices) != choices:
            continue
        difference = gap(summary['paired_differences'], entry['rate'], entry['policy'], action)
        if difference is None:
            continue
        value, ci, questions = difference
        if value is None or ci is None or any(v is None for v in ci):
            continue
        rows.append(dict(comparison='identical_recorded_actions' if share == 1 else 'mixed_actions',
                         pairing_evidence='summary_only_not_verified_per_request',
                         minority_jobs=choices - max(entry['chosen'].values()),
                         rate=entry['rate'], policy=entry['policy'], action=list(action), share=share, questions=questions,
                         policy_value=entry[METRIC]['value'], fixed_value=fixed[entry['rate'], action][METRIC]['value'],
                         difference=value, ci95=ci, excludes_zero=ci[0] > 0 or ci[1] < 0))
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', nargs='+', required=True, help='scored run directories (with summary.json)')
    p.add_argument('--min-share', type=float, default=1.0, help='share of jobs on one action for a policy cell to count')
    p.add_argument('--output', help='also write the rows as JSON')
    args = p.parse_args(argv)
    if not 0 < args.min_share <= 1:
        p.error('--min-share must be in (0, 1]')
    rows = []
    for run in args.runs:
        summary = json.loads((Path(run) / 'summary.json').read_text())
        rows += [dict(run=Path(run).name, **r) for r in check(summary, args.min_share)]
    print('| run | rate | policy | action | share | comparison | policy | fixed | difference [95% interval] |')
    print('|---|---|---|---|---|---|---|---|---|')
    for r in rows:
        print(f"| {r['run']} | {r['rate']} | {r['policy']} | ({r['action'][0]},{r['action'][1]}) | {r['share']:.4f} | {r['comparison']} | "
              f"{r['policy_value']:.3f} | {r['fixed_value']:.3f} | {r['difference']:+.3f} [{r['ci95'][0]:+.3f}, {r['ci95'][1]:+.3f}] |")
    print('\nDiagnostic only: action agreement does not isolate sampling noise; intervals do not establish equivalence.')
    if rows:
        print(f"\n{len(rows)} pairs; {sum(r['excludes_zero'] for r in rows)} intervals exclude zero; "
              f"largest absolute difference {max(abs(r['difference']) for r in rows):.3f}")
    if args.output:
        Path(args.output).write_text(json.dumps(dict(min_share=args.min_share, metric=METRIC, rows=rows), indent=2) + '\n')


if __name__ == '__main__':
    main()
