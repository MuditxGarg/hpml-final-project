"""Measure whole-GPU energy and sensitivity to variation between matched serving blocks."""
import argparse
from collections import Counter
import csv
from pathlib import Path

import numpy as np

from controller_study import read, sha, write
from report_cap_ablation import condition, json_rows


STANDARD, FIXED, QUEUE, BLIND = '1:0', 'midpoint-cap', 'queue-midpoint', 'blind-midpoint'
PAIRS = [(FIXED, STANDARD), (QUEUE, BLIND)]
LABELS = {STANDARD: 'Standard 2,048', FIXED: 'Fixed 1,536', QUEUE: 'Queue-aware', BLIND: 'Load-blind'}
TOKEN_COUNTER = 'vllm:generation_tokens_total'
DRAW_SEED = 20261234


def power_integral(device, start, end, max_gap=2.5):
    readings = [(v['at_s'], v['gpu']['power.draw']) for v in device
                if v.get('gpu') and v['gpu'].get('power.draw') is not None]
    if len(readings) < 2 or not np.isfinite([start, end]).all() or end <= start:
        return None, 'missing power samples or an invalid cell duration'
    t, watts = np.asarray(readings, dtype=float).T
    if not np.isfinite(t).all() or (np.diff(t) <= 0).any():
        return None, 'invalid or unordered sample times'
    # Keep one sample on either side for edge interpolation where available.
    left = max(0, int(np.searchsorted(t, start, side='right')) - 1)
    right = min(len(t), int(np.searchsorted(t, end, side='left')) + 1)
    t, watts = t[left:right], watts[left:right]
    if len(t) < 2 or not np.isfinite(watts).all() or (watts <= 0).any():
        return None, 'insufficient valid power measurements'
    if abs(t[0] - start) > max_gap or abs(t[-1] - end) > max_gap or (np.diff(t) > max_gap).any():
        return None, 'power coverage gap exceeds 2.5 seconds'
    grid = np.r_[start, t[(t > start) & (t < end)], end]
    power = np.interp(grid, t, watts)
    return float(np.sum(np.diff(grid) * (power[1:] + power[:-1]) / 2)), None


def cell_energy(raw, seeds, summary_rows):
    energy, inputs = {}, {}
    for seed in seeds:
        block = raw / f'attempt-1/runs/seed-{seed}/seed-{seed}-recorded'
        for cell in read(block / 'cells.json'):
            arm = condition(cell)
            server = block / (cell['cell'] + '-server.jsonl')
            gpu = block / (cell['cell'] + '-gpu.jsonl')
            edges = [r['at_s'] for r in json_rows(server) if TOKEN_COUNTER in r.get('metrics', {})]
            if len(edges) < 2 or not np.isclose(edges[-1] - edges[0], cell['cell_wall_s'], rtol=0, atol=1e-8):
                raise ValueError(f'Server measurement window differs in {seed}/{arm}')
            value, reason = power_integral(json_rows(gpu), edges[0], edges[-1])
            row = summary_rows[seed, arm]
            if not np.isclose(float(row['wall_s']), cell['cell_wall_s'], rtol=0, atol=1e-8):
                raise ValueError('Curated and raw cell durations differ')
            energy[seed, arm] = dict(seed=seed, arm=arm, joules=value, missing_reason=reason,
                timely_deliveries=int(row['timely_bg']) + int(row['timely_target']), seconds=cell['cell_wall_s'])
            for f in (server, gpu):
                inputs[str(f.relative_to(raw))] = sha(f)
    return energy, inputs


def failure(row):
    if int(row['timely']):
        return 'timely correct'
    if int(row['correct']):
        return 'correct after deadline'
    if row['status'] == 'no_answer':
        return 'no extracted answer'
    if row['status'] == 'completed':
        return 'completed wrong'
    return 'transport failure'


def resample(data, statistic):
    """Resample paired blocks. Every sampled numerator travels with its denominator."""
    n = len(data)
    if n == 0:
        return dict(blocks=0, value=None, ci95=None, leave_one_out=None)
    total = data.sum(axis=0)
    point = statistic(total)
    result = dict(blocks=n, value=float(point) if np.isfinite(point) else None, ci95=None, leave_one_out=None)
    if n < 2:
        return result
    weights = np.random.default_rng(DRAW_SEED).multinomial(n, np.full(n, 1/n), size=10_000)
    estimates = statistic((weights @ data.reshape(n, -1)).reshape((-1,) + data.shape[1:]))
    omit = statistic(total - data)
    if np.isfinite(estimates).all():
        result['ci95'] = np.quantile(estimates, [.025, .975]).tolist()
    if np.isfinite(omit).all():
        result['leave_one_out'] = [float(omit.min()), float(omit.max())]
    return result


def change(x, numerator, denominator, relative=True):
    with np.errstate(divide='ignore', invalid='ignore'):
        ratios = x[..., numerator] / x[..., denominator]
        if relative:
            return ratios[..., 0] / ratios[..., 1] - 1
        return ratios[..., 0] - ratios[..., 1]


def contrast(left, right, seeds, targets, energy):
    aggregates, energies = [], []
    wins, losses = Counter(), Counter()
    for seed in seeds:
        rows = [[r for r in targets if int(r['seed']) == seed and r['arm'] == arm] for arm in (left, right)]
        a, b = [{r['question']: r for r in side} for side in rows]
        if not a or a.keys() != b.keys() or any(len(side) != len(a) for side in rows):
            raise ValueError('Incomplete or duplicated per-question pairs')
        for question in a:
            s, t = failure(a[question]), failure(b[question])
            if s == 'timely correct' and t != s:
                wins[t] += 1
            if t == 'timely correct' and s != t:
                losses[s] += 1
        aggregates.append([[len(side), sum(int(r['timely']) for r in side), sum(float(r['gpu_s']) for r in side)] for side in rows])
        cells = [energy[seed, arm] for arm in (left, right)]
        if all(c['joules'] is not None for c in cells):
            energies.append([[c['joules'], c['timely_deliveries']] for c in cells])
    agg = np.asarray(aggregates)
    return dict(relative_target_efficiency=resample(agg, lambda x: change(x, 1, 2)),
                timely_accuracy_gap=resample(agg, lambda x: change(x, 1, 0, relative=False)),
                relative_joules_per_timely_delivery=resample(np.asarray(energies), lambda x: change(x, 0, 1)),
                timely_only_left=dict(wins), timely_only_right=dict(losses))


def analyze(raw, targets_file, cells_file):
    with targets_file.open() as f:
        targets = list(csv.DictReader(f))
    with cells_file.open() as f:
        cell_list = list(csv.DictReader(f))
    summary = {(int(r['seed']), r['arm']): r for r in cell_list}
    if len(summary) != len(cell_list):
        raise ValueError('Duplicate measured cell')
    seeds = sorted({int(r['seed']) for r in targets})
    arms = {r['arm'] for r in targets}
    energy, inputs = cell_energy(raw, seeds, summary)
    results = {a + ' minus ' + b: contrast(a, b, seeds, targets, energy)
               for a, b in PAIRS if {a, b}.issubset(arms)}
    return dict(seeds=seeds, contrasts=results, energy_by_cell=list(energy.values()),
                inputs=dict(raw_root=str(raw), source_sha256=sha(Path(__file__)), targets_sha256=sha(targets_file),
                            cells_sha256=sha(cells_file), telemetry_sha256=inputs))


def interval(r):
    value, bounds = r['value'], r['ci95']
    if value is None:
        return 'unavailable'
    text = f'{100*value:+.1f}'
    return text if bounds is None else f'{text} [{100*bounds[0]:+.1f}, {100*bounds[1]:+.1f}]'


def describe(result, title):
    energy = result['energy_by_cell']
    valid = sum(r['joules'] is not None for r in energy)
    lines = ['# ' + title, '', f'{len(result["seeds"])} matched traffic blocks contributed. '
             f'GPU power measurements covered {valid}/{len(energy)} complete cell windows.', '',
             '| Comparison | Target efficiency change (%) | Timely accuracy change (points) | GPU joules per timely delivery change (%) | Energy pairs |',
             '|---|---:|---:|---:|---:|']
    for key, metrics in result['contrasts'].items():
        left, right = key.split(' minus ')
        e, q, j = (metrics[k] for k in ('relative_target_efficiency', 'timely_accuracy_gap', 'relative_joules_per_timely_delivery'))
        lines.append(f'| {LABELS[left]} versus {LABELS[right]} | {interval(e)} | {interval(q)} | {interval(j)} | {j["blocks"]} |')
    lines.extend(['', 'Brackets give paired 95% percentile intervals from resampling complete traffic blocks. '
                  'Energy includes the GPU during warm-up, measurement and drain. Each timely background delivery and correct timely target counts once.', ''])
    for key, metrics in result['contrasts'].items():
        left, right = (LABELS[x] for x in key.split(' minus '))
        for winner, other, counts in ((left, right, metrics['timely_only_left']), (right, left, metrics['timely_only_right'])):
            breakdown = ', '.join(f'{n} {cause}' for cause, n in sorted(counts.items()))
            lines.append(f'{winner} alone was timely and correct for {sum(counts.values())} paired offers. '
                         + (f'The corresponding {other} outcomes included {breakdown}.' if counts else '') + '\n')
        span = metrics['relative_target_efficiency']['leave_one_out']
        if span:
            lines.append(f'Omitting one block at a time gave target efficiency changes from {100*span[0]:+.1f}% to '
                         f'{100*span[1]:+.1f}% for {left} versus {right}.\n')
    return '\n'.join(lines).rstrip() + '\n'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('raw', 'targets', 'cells', 'json', 'report'):
        p.add_argument('--' + arg, type=Path, required=True)
    p.add_argument('--title', default='Block sensitivity, timely outcomes and whole-GPU energy')
    args = p.parse_args()
    findings = analyze(args.raw, args.targets, args.cells)
    write(args.json, findings)
    args.report.write_text(describe(findings, args.title))
