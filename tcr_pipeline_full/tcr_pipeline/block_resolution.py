"""Exact six-block sensitivity checks, separate from the frozen live decision."""
import argparse
import itertools
import json
import math
from pathlib import Path

import numpy as np

import stopping_pressure as pressure


STUDY = pressure.STUDY.parent / '2026-12-16-pressure-resolution'
BLOCKS = 6
SEED = 984103


def draws():
    """Collapse ordered resamples to their multiplicities, preserving exact probability mass."""
    rows, counts = [], []
    for sample in itertools.combinations_with_replacement(range(BLOCKS), BLOCKS):
        weights = [sample.count(b) for b in range(BLOCKS)]
        rows.append(weights)
        counts.append(math.factorial(BLOCKS) // math.prod(math.factorial(n) for n in weights))
    if sum(counts) != BLOCKS ** BLOCKS:
        raise ValueError('Invalid bootstrap weights')
    return np.array(rows), np.array(counts)


def limits():
    _, plan, _, _ = pressure.locked_inputs()
    if plan['blocks'] != BLOCKS:
        raise ValueError('Only the six-block design is supported')
    exact, counts = draws()
    registered = np.random.default_rng(SEED).multinomial(BLOCKS, [1/BLOCKS] * BLOCKS, size=20000)
    missing, patterns = [], []
    for n in range(BLOCKS + 1):
        samples = []
        fraction = ((BLOCKS - n) / BLOCKS) ** BLOCKS
        for active in itertools.combinations(range(BLOCKS), n):
            omitted = exact[:, active].sum(axis=1) == 0
            if not math.isclose(counts[omitted].sum() / counts.sum(), fraction):
                raise ValueError('Analytic and exact omission frequencies differ')
            samples.append(float(np.mean(registered[:, active].sum(axis=1) == 0)))
        missing.append(dict(differing_blocks=n, exact=fraction, seeded_min=min(samples), seeded_max=max(samples)))
        for losses in range(BLOCKS - n + 1):
            change = [1] * n + [-1] * losses + [0] * (BLOCKS - n - losses)
            diffs = np.repeat(exact @ change, counts)
            lower = float(np.quantile(diffs, .05))
            patterns.append(dict(wins=n, losses=losses, ties=BLOCKS - n - losses, pooled=sum(change),
                                 nonpositive=float(np.mean(diffs <= 0)), lower_hits=lower,
                                 positive=sum(change) > 0 and lower > 0))
    old = pressure.read(pressure.STUDY / 'pressure.json')
    return dict(blocks=BLOCKS, ordered=int(counts.sum()), multiplicities=len(counts), seed=SEED,
                omitted=missing, patterns=patterns, archive=old['scheduled']['changed_paths_by_block'],
                versions=dict(numpy=np.__version__), sources=dict(
                    pressure=pressure.digest(pressure.STUDY / 'pressure.json'),
                    lock=pressure.digest(pressure.INPUTS / 'live-lock.json'),
                    input_design=pressure.digest(pressure.INPUTS / 'live-design.json'),
                    design=pressure.digest(STUDY / 'design.md'),
                    audit=pressure.digest(Path(pressure.__file__)), code=pressure.digest(Path(__file__))))


def exact_comparison(cells, rivals):
    """One row per block, one column per competitor, plus the adaptive policy."""
    names = [*rivals, 'adaptive']
    if not rivals or len(set(names)) != len(names):
        raise ValueError('Missing or duplicate comparators')
    arr = np.array([[cells[b, arm] for arm in names] for b in range(BLOCKS)], dtype=float)
    hits, time = arr[:, :, 0], arr[:, :, 1]
    if (not np.isfinite(arr).all() or np.any((hits < 0) | (hits > 12) | (hits != np.floor(hits)))
            or np.any(time <= 0)):
        raise ValueError('Invalid successes or duration')
    combinations, count = draws()
    w = np.vstack([np.ones(BLOCKS), 1 - np.eye(BLOCKS), combinations])
    h, t = w @ hits, w @ time
    rates = h / t
    strongest = rates[:, :-1].max(axis=1)
    gap = rates[:, -1] - strongest
    j = int(rates[0, :-1].argmax())
    observed, other = h[0, -1], h[0, j]
    wall, baseline = t[0, -1], t[0, j]
    effect_hits = .5 * (observed - other) * (1/wall + 1/baseline)
    effect_time = .5 * (observed + other) * (1/wall - 1/baseline)
    ties = rates[BLOCKS+1:, :-1] == strongest[BLOCKS+1:, None]
    frequencies = (count @ (ties / ties.sum(axis=1, keepdims=True))) / count.sum()
    delta_hits = h[:, -1] - h[:, :-1].max(axis=1)
    nonpositive = lambda v: float(np.average(v[BLOCKS+1:] <= 0, weights=count))

    def quantile(v):
        return float(np.quantile(np.repeat(v[BLOCKS+1:], count), .05))

    radius = 0.
    if gap[0] > 0:
        # The strongest rival can change as the timing adjustment grows.
        crossing = (observed * t[0, :-1] - h[0, :-1] * wall) / (BLOCKS * (observed + h[0, :-1]))
        radius = float(min(time[:, :-1].min(), crossing.min()))
    return dict(best=rivals[j], difference=float(gap[0]), exact_lower95=quantile(gap),
                nonpositive=nonpositive(gap), omit_one=gap[1:BLOCKS+1].tolist(),
                best_frequency=dict(zip(rivals, frequencies.tolist())),
                count_effect=float(effect_hits), time_effect=float(effect_time),
                equal_time_gap=float(delta_hits[0] / wall), equal_time_lower95=quantile(delta_hits / t[:, -1]),
                equal_time_nonpositive=nonpositive(delta_hits), timing_radius_s=radius)


def live(folder):
    audit = pressure.live(folder)
    _, plan, _, _ = pressure.locked_inputs()
    grid = [f'fixed-{n}-{b}' for n in plan['fixed_widths'] for b in plan['fixed_budgets']]
    controls = plan['other_controls']
    cells = {}
    for b, arm in itertools.product(range(BLOCKS), grid + controls + ['adaptive']):
        row = pressure.read(folder / f'block-{b}-{arm}.json')
        cells[b, arm] = row['correct_on_time'], row['gpu_seconds']
    answers = {}
    for k, rivals in [('all_controls', grid + controls), ('fixed', grid),
                      ('constant_pressure', ['selected-light', 'selected-busy'])]:
        result = exact_comparison(cells, rivals)
        reported = audit['paired'][k]
        if not math.isclose(result['difference'], reported['difference'], abs_tol=1e-12):
            raise ValueError('Point estimate changed')
        result['registered_draw_lower95'] = reported['lower95']
        answers[k] = result
    return dict(registered_pass=audit['registered_pass'], measured_both=audit['measured_both'],
                pressure_sensitive_blocks=audit['blocks']['sensitive'],
                stopped_sooner_blocks=audit['blocks']['earlier_vs_light'],
                continued_blocks=audit['blocks']['continued_vs_busy'], comparisons=answers,
                journal=audit['cell_journal'], code=pressure.digest(Path(__file__)),
                audit_code=audit['code'], design=pressure.digest(STUDY / 'design.md'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', type=Path, help='Completed and locked live output, read only')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = live(args.live) if args.live else limits()
    with args.output.open('x') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
