"""Audit load-dependent exits on archived paths or a completed, locked GPU replay."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STUDY = ROOT.parents[1] / 'docs/results/2026-12-16-budget-routing'
INPUTS = STUDY / 'inputs'
READS = (256, 512, 1024)
PROFILES = ('light', 'busy', 'light_busy_light', 'busy_light_busy')


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def locked_inputs():
    lock = read(INPUTS / 'live-lock.json')
    for name in ('live-design.json', 'split.json', 'confirmation/summary.json'):
        require(digest(INPUTS / Path(name).name) == lock['hashes'][name], f'Changed {name}')
    plan = read(INPUTS / 'live-design.json')
    summary = read(INPUTS / 'summary.json')
    ids = read(INPUTS / 'split.json')['confirmation']
    require(len(set(ids)) == len(ids) == 100 and plan['blocks'] == 6 and plan['targets_per_block'] == 12,
            'Unexpected live cohort')
    require(summary['rule'] == dict(risk=[.10, .20], patience=[1, 1], start=[256, 256], drafts=1)
            and plan['busy_threshold'] == 1, 'Unexpected policy')
    return lock, plan, summary, ids


def archived_row(row, trace):
    """Check a recorded choice against original grades, answer keys and generated lengths."""
    b = trace['b']
    stop = row['stop_readout']
    budget = 2048 if stop == 'terminal' else int(stop)
    used = min(trace['L'], budget)
    answer = b[str(budget)]
    if stop != 'terminal':
        require(budget in READS and budget < trace['L'] and answer['key']
                and answer['key'] == b['0']['key'], 'Invalid draft-confirmed exit')
    probes = [k for k in READS if k < used] + [budget]
    tokens = sum(b[str(k)]['ft'] for k in probes)
    expected = dict(native_thinking=trace['L'], used_thinking=used, readouts=len(probes),
                    paid_readout=tokens, paid_draft=b['0']['ft'], n_draft=1,
                    correct=int(answer['ok']), full_correct=int(b['2048']['ok']))
    require(all(int(row[k]) == v for k, v in expected.items())
            and row['emitted_key'] == (answer['key'] or '') and row['full_key'] == (b['2048']['key'] or ''),
            'Inconsistent archived answer or token charge')
    return dict(budget=budget, thinking=used, correct=expected['correct'], draft=b['0']['ft'],
                readout=tokens, paid=used + tokens + b['0']['ft'], full=trace['L'],
                paid_base=trace['L'] + b['2048']['ft'], base=expected['full_correct'])


def panel(profiles, ids):
    keys = [(q, i) for q in ids for i in range(16)]
    light, busy = profiles['light'], profiles['busy']
    changes = []
    for key in keys:
        l, b = light[key], busy[key]
        require(all(b['budget'] <= rows[key]['budget'] <= l['budget'] for rows in profiles.values()),
                'Switching profile outside constant-pressure envelope')
        if l['budget'] != b['budget']:
            changes.append(dict(question=key[0], trace=key[1], light=l['thinking'], busy=b['thinking'],
                                correct_delta=b['correct'] - l['correct'], tokens_saved=l['paid'] - b['paid']))
    affected = Counter(r['question'] for r in changes)
    means = {}
    for name, rows in profiles.items():
        means[name] = {metric: sum(rows[k][metric] for k in keys) / len(keys)
                       for metric in rows[keys[0]] if metric != 'budget'}
        means[name]['early_rate'] = sum(rows[k]['budget'] < 2048 for k in keys) / len(keys)
        means[name]['changed_vs_light'] = sum(rows[k]['budget'] != light[k]['budget'] for k in keys)
    return dict(questions=len(ids), paths=len(keys), affected_questions=len(affected),
                changed_paths=len(changes), changes=changes,
                no_change_probability=math.prod(1 - n / 16 for n in affected.values()),
                mean_thinking_saved=sum(r['light'] - r['busy'] for r in changes) / len(keys),
                mean_generated_saved=sum(r['tokens_saved'] for r in changes) / len(keys),
                profiles=means)


def offline():
    _, _, summary, ids = locked_inputs()
    sources = read(STUDY.parent / '2026-12-16-thinking-stops/results.json')['sources']['rollouts_v2']
    traces = {}
    for name, sha in sources.items():
        path = ROOT / 'tcr_results/main/rollouts_v2' / name
        require(digest(path) == sha, 'Rollouts changed')
        for q in read(path):
            if q['id'] in ids:
                for i, trace in enumerate(q['traces']):
                    traces[q['id'], i] = trace
    require(len(traces) == 1600, 'Missing confirmation traces')
    profiles = {p: {} for p in PROFILES}
    decisions = INPUTS / 'decisions.csv.gz'
    require(digest(decisions) == 'a7636efcd57d0f5c705c35454902c3cf022ed728c792f5187b9342d70b636268',
            'Changed confirmation decisions')
    with gzip.open(decisions, 'rt') as f:
        for row in csv.DictReader(f):
            records = profiles[row['profile']]
            key = row['question'], int(row['trace'])
            require(key not in records, 'Duplicate archived decision')
            records[key] = archived_row(row, traces[key])
    require(all(set(rows) == set(traces) for rows in profiles.values()), 'Incomplete pressure profile')
    all_questions = panel(profiles, ids)
    for profile, means in all_questions['profiles'].items():
        for k in ('thinking', 'paid', 'correct', 'readout', 'draft', 'full', 'paid_base', 'base'):
            require(math.isclose(means[k], summary['profiles'][profile][k]), f'Mismatched {profile} {k}')
    live_ids = ids[28:]
    scheduled = panel(profiles, live_ids)
    scheduled['changed_paths_by_block'] = [
        panel(profiles, live_ids[i:i+12])['changed_paths'] for i in range(0, 72, 12)]
    return dict(confirmation=all_questions, scheduled=scheduled,
                inputs={p.name: digest(p) for p in sorted(INPUTS.iterdir()) if p.is_file()},
                code=digest(Path(__file__)), design=digest(STUDY / 'design.md'))



def adaptive_events(target, limits):
    """Evaluate both rules on observed prefixes only. Missing telemetry defaults to light."""
    readings = target['readouts']
    require(readings, 'No readout')
    events = Counter()
    chosen = None
    for index, item in enumerate(readings):
        last = index == len(readings) - 1
        if item['terminal']:
            require(last, 'Observation after terminal answer')
            break
        require(index < len(READS) and item['b'] == READS[index], 'Out-of-order checkpoint')
        waiting = item['waiting']
        require(waiting is None or (isinstance(waiting, int) and waiting >= 0), 'Invalid pressure')
        measured = waiting is not None
        busy = measured and waiting > 0
        require(item['pressure'] == int(busy), 'Pressure disagrees with scheduler')
        events[('busy' if busy else 'light') if measured else 'missing'] += 1
        risk = item['risk']
        agreement = bool(item['key'] and item['key'] == target['draft_key'])
        require(agreement == (risk is not None) and (risk is None or math.isfinite(risk)),
                'Missing or inconsistent draft agreement score')
        if agreement and limits[0] < risk <= limits[1]:
            if measured:
                events['sensitive'] += 1
                events['earlier_vs_light' if busy else 'continued_vs_busy'] += 1
            else:
                events['sensitive_missing'] += 1
        if agreement and risk <= limits[int(busy)]:
            chosen = item['b']
            require(last, 'Observation after a stopping decision')
        elif last:
            raise ValueError('Missing fallback or continuation')
    require(chosen == target['selected_budget'] and (chosen is None or chosen == target['policy_thought']),
            'Selected budget differs from rule')
    return events


def tokens(target):
    if 'lanes' in target:
        return Counter({k: sum(lane[k] for lane in target['lanes']) for k in ('thought', 'readout', 'draft')})
    require(target['observed_lookahead'] >= 0 and target['observed_generated_thought'] ==
            target['policy_thought'] + target['observed_lookahead'], 'Incorrect lookahead charge')
    return Counter(thought=target['policy_thought'], lookahead=target['observed_lookahead'],
                   draft=target['draft_tokens'], readout=sum(a['tokens'] for a in target['readouts']))


def paired_rates(measures, grid, controls):
    import numpy as np
    arms = grid + controls + ['adaptive']
    data = np.array([[measures[b, a] for a in arms] for b in range(6)])
    rng = np.random.default_rng(984103)
    weights = np.vstack((np.ones(6), rng.multinomial(6, [1 / 6] * 6, size=20000)))
    total = np.einsum('db,bak->dak', weights, data)
    rates = total[:, :, 0] / total[:, :, 1]
    def comparison(names):
        subset = rates[:, [arms.index(a) for a in names]]
        diff = rates[:, -1] - subset.max(axis=1)
        return dict(best=names[int(subset[0].argmax())], difference=float(diff[0]),
                    lower95=float(np.quantile(diff[1:], .05)))
    return dict(rates=dict(zip(arms, rates[0].tolist())), fixed=comparison(grid),
                all_controls=comparison(grid + controls),
                constant_pressure=comparison(['selected-light', 'selected-busy']),
                versus_light=comparison(['selected-light']), versus_busy=comparison(['selected-busy']))


def live(path):
    """Read the completed job without changing its registered comparison or any artifacts."""
    lock, plan, summary, ids = locked_inputs()
    require(read(path / 'status.json')['status'] == 'complete', 'Run is incomplete')
    require(read(path / 'run-identity.json')['lock'] == lock, 'Run does not match the frozen design')
    original = read(path / 'summary.json')
    journal = read(path / 'cell-hashes.json')
    grid = [f'fixed-{n}-{b}' for n in plan['fixed_widths'] for b in plan['fixed_budgets']]
    controls = plan['other_controls']
    arms = grid + controls + ['adaptive']
    require(len(journal) == original['complete_cells'] == 6 * len(arms), 'Incomplete live blocks')
    background = read(path / 'calibration.json')['background']
    require(background in (24, 48, 72), 'Unqualified background')
    measured, workload = {}, {a: Counter() for a in arms}
    events, questions, blocks = Counter(), Counter(), Counter()
    diagnostics = []
    for b in range(6):
        by_block = Counter()
        for arm in arms:
            name = f'block-{b}-{arm}.json'
            require(journal.get(name) == digest(path / name), 'Cell digest mismatch')
            cell = read(path / name)
            require(cell['arm'] == arm and cell['block'] == b and not cell['errors']
                    and math.isfinite(cell['gpu_seconds']) and cell['gpu_seconds'] > 0, 'Invalid serving cell')
            require([t['q'] for t in cell['targets']] == ids[28+12*b:40+12*b]
                    and len(cell['background']) == background, 'Incomplete workload')
            timely = 0
            for t in cell['targets']:
                require('error' not in t and t['on_time'] == (t['latency'] <= plan['deadline_s']),
                        'Serving failure or wrong deadline')
                timely += int(t['correct'] and t['on_time'])
                workload[arm].update(tokens(t))
                if arm == 'adaptive':
                    counts = adaptive_events(t, summary['rule']['risk'])
                    by_block.update(counts)
                    questions.update(counts.keys())
            require(timely == cell['correct_on_time'], 'Incorrect timely count')
            measured[b, arm] = (timely, cell['gpu_seconds'])
        events.update(by_block)
        blocks.update(by_block.keys())
        diagnostics.append(dict(block=b + 1, **by_block))
    for k in ('busy', 'light', 'missing', 'sensitive', 'earlier_vs_light', 'continued_vs_busy', 'sensitive_missing'):
        events.setdefault(k, 0)
        questions.setdefault(k, 0)
        blocks.setdefault(k, 0)
    result = paired_rates(measured, grid, controls)
    for new, old in [('fixed', 'fixed_grid_only'), ('all_controls', 'all_comparators')]:
        require(all(math.isclose(result[new][k], original[old][k], abs_tol=1e-12)
                    for k in ('difference', 'lower95')), 'Paired comparison mismatch')
    usable = bool(events['light'] and events['busy'])
    expected = usable and result['all_controls']['difference'] > 0 and result['all_controls']['lower95'] > 0
    require(usable == original['valid'] and expected == original['pass_live'], 'Registered decision mismatch')
    for values in workload.values():
        values['total'] = sum(values.values())
    return dict(registered_pass=expected, measured_both=usable, checkpoints=events, questions=questions,
                blocks=blocks, per_block=diagnostics, generated_target_tokens=workload, paired=result,
                cell_journal=digest(path / 'cell-hashes.json'), code=digest(Path(__file__)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', type=Path, help='Completed locked live job directory')
    parser.add_argument('--output', type=Path, required=True, help='New JSON report')
    args = parser.parse_args()
    result = live(args.live) if args.live else offline()
    with args.output.open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print('Pressure audit complete', args.output)
