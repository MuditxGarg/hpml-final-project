"""Apply the frozen #11 decision rule (PROTOCOL.md) to a scored run. Reads summary.json; prints and writes decision.json.

Per schedule: the best fixed action is the fixed action with the highest correct_within_loose (hindsight).
The schedule passes if kv-ladder minus that action has a paired 95% interval entirely above zero.
#11 passes if both schedules pass; a partial pass if exactly one does; otherwise it fails.
"""
import json
import sys
from pathlib import Path

METRIC = 'correct_within_loose'
summary = json.loads(Path(sys.argv[1]).read_text())
label = lambda a: a['policy'] or f"({a['n']},{a['budget']})"
key = lambda v: v if isinstance(v, str) else tuple(v)
result = {}
for schedule in ('step', 'square'):
    entries = [a for a in summary['actions'] if a['rate'] == schedule]
    fixed = [a for a in entries if not a['policy']]
    top = max(a[METRIC]['value'] for a in fixed)
    tied = [a for a in fixed if a[METRIC]['value'] == top]  # DEVIATIONS.md: with a tie, kv-ladder must beat every tied action
    gaps = {}
    for best in tied:
        target = (best['n'], best['budget'])
        for d in summary['paired_differences']:
            if d['rate'] != schedule or d['metric'] != METRIC:
                continue
            if key(d['action']) == 'kv-ladder' and key(d['minus']) == target:
                gaps[label(best)] = dict(value=d['value'], ci95=d['ci95'])
            elif key(d['minus']) == 'kv-ladder' and key(d['action']) == target:
                gaps[label(best)] = dict(value=-d['value'], ci95=[-d['ci95'][1], -d['ci95'][0]])
    passed = len(gaps) == len(tied) and all(g['ci95'][0] > 0 for g in gaps.values())
    gap = gaps if len(tied) > 1 else next(iter(gaps.values()), None)
    best = tied[0]
    result[schedule] = dict(best_fixed=' and '.join(label(a) for a in tied), best_fixed_value=top,
                            kv_ladder_value=next(a[METRIC]['value'] for a in entries if a['policy'] == 'kv-ladder'),
                            kv_ladder_minus_best=gap, passes=passed,
                            all_entries={label(a): dict(value=a[METRIC]['value'], ci95=a[METRIC]['ci95']) for a in entries})
passes = sum(r['passes'] for r in result.values())
result['decision'] = 'pass' if passes == 2 else 'partial pass (' + next(s for s in ('step', 'square') if result[s]['passes']) + ')' if passes == 1 else 'fail'
out = Path(sys.argv[1]).parent / 'decision.json'
out.write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
