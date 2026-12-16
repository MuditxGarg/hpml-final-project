"""Exact deadline curves from historical controller replays, keeping every cell's time fixed."""
import argparse
from bisect import bisect_right
from collections import defaultdict
import csv
from dataclasses import dataclass
import itertools
import json
import math
from pathlib import Path

import whole_gpu as archived


ROOT = archived.ROOT
BASE = archived.STUDY
STUDY = ROOT / '2026-12-16-deadline-sensitivity'


@dataclass(frozen=True)
class Measured:
    wall: float
    correct_latencies: tuple

    def area(self, low, high):
        return math.fsum(max(0., min(1., (high-x)/(high-low))) for x in self.correct_latencies)

    def hits(self, deadline):
        return bisect_right(self.correct_latencies, deadline)


def join(a, b):
    return Measured(a.wall+b.wall, tuple(sorted(a.correct_latencies+b.correct_latencies)))


def endpoints(row, totals):
    """Monotonicity only, valid even where the raw timestamps are missing."""
    candidate = totals[row['arm']]
    best_low = max(float(totals[a]['tight_rate']) for a in archived.FIXED)
    best_high = max(float(totals[a]['whole']) for a in archived.FIXED)
    upper = float(candidate['whole']) - best_low
    lower = float(candidate['tight_rate']) - best_high
    return dict(lower=lower, upper=upper, impossible=upper <= 0)


def read_series(study, paths):
    limits, episodes = archived.load_series(paths)
    inputs = [ROOT / Path(file).with_name('scored.jsonl') for file in paths]
    records = defaultdict(dict)
    for path in inputs:
        for line in path.read_text().splitlines():
            row = json.loads(line)
            arm = row.get('policy') or f"{row['n']}:{row['budget']}"
            key = row['rate'], row['seed'], arm
            if row['question'] in records[key]:
                raise ValueError('Duplicate score')
            records[key][row['question']] = row
    by_load = {}
    for label, blocks in episodes.items():
        by_load[label] = {}
        for seed, block in blocks.items():
            cells = by_load[label][seed] = {}
            expected = set(records[label, seed, archived.FIXED[0]])
            for arm, counts in block.items():
                trials = records.pop((label, seed, arm))
                if trials.keys() != expected or len(trials) != counts.jobs:
                    raise ValueError('Unmatched question sets')
                values = tuple(sorted(x['latency_s'] for x in trials.values() if x['correct']))
                if any(not math.isfinite(v) or v < 0 for v in values):
                    raise ValueError('Invalid completion time')
                cell = Measured(counts.wall, values)
                if ((len(values), cell.hits(limits['tight']), cell.hits(limits['loose'])) !=
                        (counts.eventual, counts.tight, counts.loose)):
                    raise ValueError(f'Scores disagree with endpoint counters in {study}')
                cells[arm] = cell
    if records:
        raise ValueError('Unaccounted scored cells')
    if all(k in by_load for k in archived.CONSTANT):
        light, busy = (by_load[k] for k in archived.CONSTANT)
        by_load[archived.PAIRED] = {
            s: {arm: join(light[s][arm], busy[s][arm]) for arm in light[s]} for s in sorted(light.keys() & busy.keys())}
    return limits, by_load, {str(p.relative_to(ROOT)): archived.sha(p) for p in inputs}


def append_range(spans, a, b):
    if spans and spans[-1][1] == a:
        spans[-1][1] = b
    else:
        spans.append([a, b])


def curve(blocks, arm, low, high):
    if not 0 < low < high:
        raise ValueError('Invalid deadline interval')
    names = [*archived.FIXED, arm]
    keys = sorted(blocks)
    if not 2 <= len(keys) <= 5:
        raise ValueError('Expected two to five complete seeds')
    full_area = {s: {a: blocks[s][a].area(low, high) for a in names} for s in keys}

    def average(sample):
        return {a: sum(full_area[s][a] for s in sample) / sum(blocks[s][a].wall for s in sample) for a in names}

    def gap(rates):
        return rates[arm] - max(rates[a] for a in archived.FIXED)

    averages = average(keys)
    fixed = max(archived.FIXED, key=averages.get)
    per_seed = {s: gap(average([s])) for s in keys}
    draws = [gap(average(sample)) for sample in itertools.product(keys, repeat=len(keys))]
    cells = {a: Measured(sum(blocks[s][a].wall for s in keys),
                         tuple(sorted(t for s in keys for t in blocks[s][a].correct_latencies))) for a in names}
    cuts = sorted({low, high, *(v for m in cells.values() for v in m.correct_latencies if low < v < high)})
    pool_wins, every_wins = [], []
    fixed_seconds = {a: 0. for a in archived.FIXED}
    integral = 0.

    def at(row, t):
        return {a: row[a].hits(t) / row[a].wall for a in names}

    for x, y in zip(cuts, cuts[1:]):
        rates = at(cells, x)
        leader = max(archived.FIXED, key=rates.get)
        fixed_seconds[leader] += y-x
        integral += gap(rates) * (y-x)
        if gap(rates) > 0:
            append_range(pool_wins, x, y)
        if all(gap(at(blocks[s], x)) > 0 for s in keys):
            append_range(every_wins, x, y)
    length = high-low
    uniform = gap(averages)
    envelope = integral/length
    if envelope > uniform + 1e-10:
        raise ValueError('Deadline-specific benchmark weaker than a single action')

    def measure(spans):
        return sum(b-a for a, b in spans) / length

    summary = dict(tight_s=low, loose_s=high, best_fixed=fixed, mean_rate=averages[arm],
                   fixed_rate=averages[fixed], uniform_gap=uniform,
                   relative=uniform/averages[fixed] if averages[fixed] else None,
                   boot_low=archived.quantile(draws, .025), boot_high=archived.quantile(draws, .975),
                   seed_wins=sum(v > 0 for v in per_seed.values()), gap_against_envelope=envelope,
                   win_fraction=measure(pool_wins), all_seed_fraction=measure(every_wins),
                   tight_gap=gap(at(cells, low)), loose_gap=gap(at(cells, high)))
    detail = dict(intervals=pool_wins, all_seed_intervals=every_wins, per_seed=per_seed,
                  fixed_seconds=fixed_seconds, mean_rates=averages, segments=len(cuts)-1)
    return summary, detail


def read_table(name):
    with (BASE / (name + '.csv')).open() as fp:
        return list(csv.DictReader(fp))


def run(output):
    if output.exists():
        raise FileExistsError(output)
    totals = defaultdict(dict)
    for r in read_table('totals'):
        totals[r['study'], r['load']][r['arm']] = r
    studies, checks, scores, spans, sources = {}, [], [], [], {}
    for row in read_table('comparisons'):
        study, load, arm = (row[k] for k in ('study', 'load', 'arm'))
        ids = dict(study=study, load=load, arm=arm, seeds=int(row['seeds']))
        paths = archived.SOURCES[study]
        available = all((ROOT / path).with_name('scored.jsonl').is_file() for path in paths)
        exact = available and ids['seeds'] > 1
        checks.append(dict(**ids, exact=exact, **endpoints(row, totals[study, load])))
        if not exact:
            continue
        if study not in studies:
            studies[study] = read_series(study, paths)
        deadlines, data, files = studies[study]
        sources.update(files)
        summary, detail = curve(data[load], arm, deadlines['tight'], deadlines['loose'])
        for key, metric in [('loose_gap', 'delta'), ('tight_gap', 'tight_rate_delta')]:
            if not math.isclose(summary[key], float(row[metric]), abs_tol=1e-12):
                raise ValueError('Archived rate check failed')
        scores.append(dict(**ids, **summary))
        spans.append(dict(**ids, **detail))
    expected = {'4080-pilot', '4080-constant', 'A6000-changing', 'A6000-absolute'}
    if set(studies) != expected or len(checks) != 53 or len(scores) != 12:
        raise ValueError('Unexpected series coverage')
    output.mkdir(parents=True, exist_ok=False)
    archived.write_csv(output / 'curves.csv', scores)
    archived.write_csv(output / 'bounds.csv', checks)
    meta = dict(spans=spans, scored=sources, inputs={k: archived.sha(BASE / k) for k in
                ('analysis.json', 'totals.csv', 'comparisons.csv')}, code=archived.sha(Path(__file__)),
                imported=archived.sha(Path(archived.__file__)), design=archived.sha(STUDY / 'design.md'))
    (output / 'ranges.json').write_text(json.dumps(meta, indent=2, allow_nan=False) + '\n')
    print('Endpoint bounds', len(checks), 'interior wins excluded', sum(r['impossible'] for r in checks))
    for r in scores:
        print(r['study'], r['load'], r['arm'], *(round(r[k], 5) for k in
              ('relative', 'win_fraction', 'all_seed_fraction')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
