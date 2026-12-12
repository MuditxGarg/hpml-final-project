"""Compare background delay with and without target traffic on identical arrival quarters."""
import argparse
from collections import Counter
import csv
from pathlib import Path

import numpy as np

from analyze_queue_outcomes import BLIND, FIXED, LABELS, QUEUE, STANDARD, resample
from controller_study import sha, write


CONTROL = '0:0'
NAMES = {**LABELS, CONTROL: 'Background only'}
PAIRS = [(arm, CONTROL) for arm in (STANDARD, FIXED, QUEUE, BLIND)] + [(FIXED, STANDARD), (QUEUE, BLIND)]


def compare(rows, seeds, pair, phases):
    coverage = Counter()
    tails, timely = [], []
    missing = 0
    for seed in seeds:
        differences = []
        block = np.zeros((2, 2))
        for phase in phases:
            left, right = [rows[seed, arm, phase] for arm in pair]
            if left['jobs'] != right['jobs']:
                raise ValueError('Background denominators differ within matched quarter')
            passes = [r['meets_loose'] == 'True' for r in (left, right)]
            category = {(True, True): 'both pass', (False, False): 'both miss',
                        (True, False): 'only first passes', (False, True): 'only second passes'}[tuple(passes)]
            coverage[category] += 1
            if left['unconditional_p95_s'] and right['unconditional_p95_s']:
                differences.append(float(left['unconditional_p95_s']) - float(right['unconditional_p95_s']))
            else:
                missing += 1
            block += [[int(r['within_loose']), int(r['jobs'])] for r in (left, right)]
        timely.append(block)
        if len(differences) == len(phases):
            tails.append([np.mean(differences), 1])

    def delivery_gap(x):
        fraction = x[..., 0] / x[..., 1]
        return fraction[..., 0] - fraction[..., 1]

    return dict(quarters=len(seeds) * len(phases), joint_outcomes=dict(coverage), missing_paired_tails=missing,
                mean_quarter_p95_gap_s=None if missing else resample(np.asarray(tails), lambda x: x[..., 0] / x[..., 1]),
                timely_background_gap=resample(np.asarray(timely), delivery_gap))


def analyze(path):
    with path.open() as f:
        raw = list(csv.DictReader(f))
    rows = {(int(r['seed']), r['arm'], r['phase']): r for r in raw}
    seeds = sorted({key[0] for key in rows})
    if not seeds or len(raw) != len(rows) or len(raw) != 20 * len(seeds):
        raise ValueError('Every complete block must have four quarters for each of five conditions')
    contrasts = {}
    for first, second in PAIRS:
        contrasts[first + ' minus ' + second] = {
            name: compare(rows, seeds, (first, second), phases)
            for name, phases in [('pressure', ('interval-1', 'interval-3')), ('recovery', ('interval-2', 'interval-4'))]}
    return dict(seeds=seeds, comparisons=contrasts, source_sha256=sha(path), analysis_sha256=sha(Path(__file__)))


def display(metric, scale=1):
    if not metric or metric['value'] is None:
        return 'unavailable'
    value = f'{scale*metric["value"]:+.2f}'
    interval = metric['ci95']
    return value if not interval else f'{value} [{scale*interval[0]:+.2f}, {scale*interval[1]:+.2f}]'


def report(result):
    lines = ['# Background impact of admitting target requests', '',
             'Each row compares the same background requests in the same traffic blocks. Positive p95 differences indicate extra delay. '
             'A positive timely-delivery difference means more background requests met the loose deadline. '
             'Brackets give 95% intervals from paired block resampling.', '',
             '| First versus second | Phase | Change in quarter p95 (s) | Change in timely deliveries (points) | Both pass | Only first passes | Only second passes | Both miss |',
             '|---|---|---:|---:|---:|---:|---:|---:|']
    for key, kinds in result['comparisons'].items():
        label = ' versus '.join(NAMES[v] for v in key.split(' minus '))
        for phase, v in kinds.items():
            counts = [str(v['joint_outcomes'].get(k, 0)) for k in ('both pass', 'only first passes', 'only second passes', 'both miss')]
            lines.append(f'| {label} | {phase.capitalize()} | {display(v["mean_quarter_p95_gap_s"])} | '
                         f'{display(v["timely_background_gap"], 100)} | ' + ' | '.join(counts) + ' |')
    lines.extend(['', '[Analysis design](background-impact-design.md) · [Paired results](background-impact.json) · [Measured quarters](background-by-quarter.csv)'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('quarters', type=Path)
    p.add_argument('--json', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    args = p.parse_args()
    r = analyze(args.quarters)
    write(args.json, r)
    args.report.write_text(report(r))
