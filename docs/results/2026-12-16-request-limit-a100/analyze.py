"""Analysis of protocol/PROTOCOL.md, written after the run finished and before any of it was scored.

Usage: python analyze.py LIMIT=SCORED_DIR [LIMIT=SCORED_DIR ...]
SCORED_DIR holds scored.jsonl, summary.json and the block directories of one arm (all seeds assembled).
Prints one JSON document: manipulation check, headroom and kv-switch per arm, and the 64 minus 128 headroom difference.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'tcr_pipeline_full' / 'tcr_pipeline'))
from matched_real_answers import bootstrap, hindsight_per_phase, ratio  # noqa: E402

DRAWS = 2000


def load(directory):
    return [json.loads(line) for line in (directory / 'scored.jsonl').read_text().splitlines()]


def by_question(rows):
    out = {}
    for r in rows:
        out.setdefault(r['question'], []).append(r)
    return out


def share(groups):
    return ratio(groups, 'correct_loose', 'job')


def arm(directory):
    records = load(directory)
    fixed = {}
    for r in records:
        if not r['policy']:
            fixed.setdefault((r['n'], r['budget']), []).append(r)
    best = max(sorted(fixed), key=lambda k: share([fixed[k]]))
    composite = hindsight_per_phase(records)
    entries = {f'({n},{b})': by_question(rows) for (n, b), rows in fixed.items()}
    entries['hindsight'] = by_question(composite)
    switch = [r for r in records if r['policy'] == 'kv-switch']
    entries['kv-switch'] = by_question(switch)
    top = entries[f'({best[0]},{best[1]})']

    def minus_best(name):
        paired = {q: (entries[name][q], top[q]) for q in top}
        gap = lambda sample: share([a for a, _ in sample]) - share([b for _, b in sample])
        return dict(value=gap(list(paired.values())), ci95=bootstrap(paired, gap, DRAWS, f'{name}:minus-best'))

    cells = json.loads((directory / 'summary.json').read_text())['cells']
    server = {}
    for cell in cells:
        path = directory / cell['block'] / f"{cell['cell']}-server.jsonl"
        samples = [json.loads(line)['metrics'] for line in path.read_text().splitlines()]
        name = 'control' if cell['n'] == 0 and not cell['policy'] else cell['policy'] or f"({cell['n']},{cell['budget']})"
        entry = server.setdefault(name, dict(preemptions=[], waiting_share=[], waiting_max=[], running_max=[], kv_max=[], background_within_tight=[]))
        waiting = [m.get('vllm:num_requests_waiting', 0.) for m in samples]
        entry['preemptions'].append(cell['preemptions'])
        entry['waiting_share'].append(sum(w > 0 for w in waiting) / len(waiting))
        entry['waiting_max'].append(max(waiting))
        entry['running_max'].append(max(m.get('vllm:num_requests_running', 0.) for m in samples))
        entry['kv_max'].append(cell['kv_cache_max'])
        entry['background_within_tight'].append(cell['background_within_tight'] / cell['background_jobs'] if cell['background_jobs'] else None)
    mean = lambda values: sum(values) / len(values)
    server = {name: dict(preemptions=sum(e['preemptions']), waiting_share=mean(e['waiting_share']), waiting_max=max(e['waiting_max']),
                         running_max=max(e['running_max']), kv_max=max(e['kv_max']),
                         background_within_tight=mean(e['background_within_tight'])) for name, e in server.items()}
    depth = {level: ratio([[dict(depth=int(str(r['chosen']) in ('1:2048', '(1, 2048)', '[1, 2048]')), job=1) for r in switch if r['phase_rate'] == level]], 'depth', 'job')
             for level in ('light', 'contended')}
    return dict(
        jobs=len(records), seeds=sorted({r['seed'] for r in records}),
        correct_within_loose={name: share(list(g.values())) for name, g in entries.items()},
        best_fixed=f'({best[0]},{best[1]})',
        hindsight_choice={level: sorted({r['chosen'] for r in composite if r['phase_rate'] == level}) for level in ('light', 'contended')},
        headroom=minus_best('hindsight'), kv_switch_minus_best=minus_best('kv-switch'),
        kv_switch_passes=minus_best('kv-switch')['ci95'][0] > 0,
        kv_switch_depth_share=depth, kv_switch_chosen_values=sorted({str(r['chosen']) for r in switch}),
        server=server,
    ), entries, f'({best[0]},{best[1]})'


def difference(first, second):
    """Headroom of the first arm minus the second, resampling the same questions in both."""
    (_, a, best_a), (_, b, best_b) = first, second
    ids = sorted(set(a[best_a]) & set(b[best_b]))
    paired = {q: (a['hindsight'][q], a[best_a][q], b['hindsight'][q], b[best_b][q]) for q in ids}
    gap = lambda s: (share([x[0] for x in s]) - share([x[1] for x in s])) - (share([x[2] for x in s]) - share([x[3] for x in s]))
    return dict(value=gap(list(paired.values())), ci95=bootstrap(paired, gap, DRAWS, 'headroom-difference'), questions=len(ids))


if __name__ == '__main__':
    arms = {name: arm(Path(path)) for name, path in (a.split('=', 1) for a in sys.argv[1:])}
    out = dict(arms={name: result for name, (result, _, _) in arms.items()})
    if '64' in arms and '128' in arms:
        out['headroom_64_minus_128'] = difference(arms['64'], arms['128'])
    print(json.dumps(out, indent=1))
