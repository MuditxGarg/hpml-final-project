"""Compare archived KV controllers on target throughput per whole device second."""
import argparse
from collections import defaultdict
import csv
from dataclasses import asdict, dataclass, fields
import hashlib
import itertools
import json
import math
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[2] / 'docs/results'
STUDY = ROOT / '2026-12-16-whole-gpu'
FIXED = ('1:0', '4:0', '1:2048')
LADDER = 'kv-ladder'
ADAPTIVE = (LADDER, 'kv-switch', 'qkv-ladder', 'kv-depth-only', 'kv-width-only', 'queue-ladder', 'two-action-kv')
CONSTANT = ('light', 'contended')
PAIRED = 'paired-episodes'
SOURCES = {
    '4080-pilot': ['2026-11-16-controller-4080/controller/summary.json'],
    '4080-constant': ['2026-11-22-controller-150q-three-seeds-4080/' + folder + '/summary.json'
                      for folder in ('policies', 'fixed')],
    '4080-changing': ['2026-11-28-time-varying-4080/summary.json'],
    '4080-long': ['2026-11-29-long-phase-4080/summary.json'],
    'A6000-constant': ['2026-11-29-a6000-replication/summary.json'],
    **{gpu + '-cross': [f'2026-11-30-cross-gpu/evidence/summary-{gpu.lower()}.json']
       for gpu in ('4080', 'A100', 'L4')},
    'A6000-changing': ['2026-11-30-varying-load-a6000/run/summary.json'],
    'A100-changing': ['2026-12-02-a100-switching-load/evidence.zip'],
    'A100-v3': ['2026-12-02-controller-v3-a100/summary.json'],
    'A6000-pilot': ['2026-12-02-dynamic-load-pilot-a6000/summary.json'],
    'A6000-width': ['2026-12-02-controller-width-ablation-a6000/summary.json'],
    'A6000-absolute': ['2026-12-02-controller-absolute-ladder-a6000/summary.json'],
    **{f'4080-kv{kv}': [f'2026-12-02-kv-saturation-4080/evidence/summary-kv{kv}.json']
       for kv in (28000, 40000, 55664)},
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Counts:
    jobs: int
    eventual: int
    loose: int
    tight: int
    wall: float
    attributed: float
    bg_jobs: int
    bg_loose: int
    bg_tight: int
    cells: int = 1

    def metrics(self):
        return dict(whole=self.loose / self.wall, attributed_rate=self.loose / self.attributed,
                    tight_rate=self.tight / self.wall, eventual_accuracy=self.eventual / self.jobs,
                    timely_accuracy=self.loose / self.jobs, attributed_share=self.attributed / self.wall,
                    bg_loose_share=self.bg_loose / self.bg_jobs, bg_tight_share=self.bg_tight / self.bg_jobs)


def combine(records):
    rows = list(records)
    return Counts(*(sum(getattr(c, f.name) for c in rows) for f in fields(Counts)))


def load_archive(path):
    if path.suffix != '.zip':
        data = json.loads(path.read_text())
        return data['latency_targets_s'], data['cells']
    with zipfile.ZipFile(path) as archive:
        rows = []
        for item in json.loads(archive.read('cells.json')):
            label = item['arm']
            controller = None if label.startswith('(') else label
            rows.append(dict(item['scored'], policy=controller, rate='square'))
        return json.loads(archive.read('source.json'))['config']['latency_targets_s'], rows


def check_block(block):
    if not set((*FIXED, LADDER)) <= set(block):
        raise ValueError('Incomplete arm set')
    if len({(c.jobs, c.bg_jobs) for c in block.values()}) != 1:
        raise ValueError('Unmatched offered workloads')
    for c in block.values():
        if not (0 <= c.tight <= c.loose <= c.eventual <= c.jobs and c.jobs > 0 and
                0 <= c.bg_tight <= c.bg_loose <= c.bg_jobs and c.bg_jobs > 0 and
                math.isfinite(c.wall) and 0 < c.attributed <= c.wall):
            raise ValueError('Invalid count or elapsed time')


def load_series(paths):
    episodes = defaultdict(lambda: defaultdict(dict))
    deadlines = None
    for path in paths:
        limits, cells = load_archive(ROOT / path)
        if deadlines is not None and limits != deadlines:
            raise ValueError('Mixed deadlines')
        deadlines = limits
        for row in cells:
            if not row['target_jobs']:
                continue
            arm = row.get('policy') or f"{row['n']}:{row['budget']}"
            block = episodes[row['rate']][row['seed']]
            if arm in block:
                raise ValueError(f'Duplicate {arm} in {path}')
            block[arm] = Counts(*(row[k] for k in (
                'target_jobs', 'target_correct', 'target_correct_loose', 'target_correct_tight',
                'cell_wall_s', 'target_gpu_s', 'background_jobs', 'background_within_loose',
                'background_within_tight')))
    for blocks in episodes.values():
        for block in blocks.values():
            check_block(block)
        if len({tuple(sorted(b)) for b in blocks.values()}) != 1:
            raise ValueError('Arm set varies within workload')
    return deadlines, episodes


def paired_episodes(light, busy):
    """Both complete cells, including their separate warmups and drains."""
    joined = {}
    for seed in sorted(light.keys() & busy.keys()):
        if light[seed].keys() != busy[seed].keys():
            raise ValueError('Different arms across loads')
        joined[seed] = {arm: combine([light[seed][arm], busy[seed][arm]]) for arm in light[seed]}
    return joined


def pooled(blocks):
    return {a: combine(b[a] for b in blocks.values()) for a in sorted(next(iter(blocks.values())))}


def strongest(totals, metric='whole'):
    return max(FIXED, key=lambda a: totals[a].metrics()[metric])


def table_from_history(light, busy, seeds):
    if not seeds:
        raise ValueError('Cannot select an action without earlier measurements')
    return tuple(strongest(pooled({s: episodes[s] for s in seeds})) for episodes in (light, busy))


def select_by_load(light, busy, frozen=None):
    paired = sorted(light.keys() & busy.keys())
    selected = {}
    result = {}
    for s in paired:
        actions = frozen or table_from_history(light, busy, [i for i in paired if i != s])
        selected[s] = actions
        result[s] = combine([light[s][actions[0]], busy[s][actions[1]]])
    return selected, result


def winning_ranges(light, busy, arm):
    """Solve the quadratic cross-products of success/time at all episode weights."""
    def line(a, field):
        lo, hi = getattr(light[a], field), getattr(busy[a], field)
        return lo, hi - lo

    def multiply(a, b):
        v, dv = line(a, 'loose')
        w, dw = line(b, 'wall')
        return v * w, v * dw + w * dv, dv * dw

    cuts = {0., 1.}
    for rival in FIXED:
        c, b, a = (x - y for x, y in zip(multiply(arm, rival), multiply(rival, arm)))
        if abs(a) < 1e-10:
            roots = [-c / b] if abs(b) > 1e-10 else []
        else:
            disc = b * b - 4 * a * c
            roots = [(-b + sign * math.sqrt(disc)) / (2 * a) for sign in (-1, 1)] if disc >= 0 else []
        cuts.update(x for x in roots if 0 < x < 1)

    def rate(a, p):
        l, h = light[a], busy[a]
        return ((1 - p) * l.loose + p * h.loose) / ((1 - p) * l.wall + p * h.wall)

    def wins(p):
        return rate(arm, p) > max(rate(other, p) for other in FIXED)

    bounds = sorted(cuts)
    return dict(includes_light=wins(0), includes_busy=wins(1),
                intervals=[(lo, hi) for lo, hi in zip(bounds, bounds[1:]) if wins((lo + hi) / 2)])


def sign_pvalue(deltas):
    n = sum(d != 0 for d in deltas)
    wins = sum(d > 0 for d in deltas)
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n


def quantile(values, fraction):
    ordered = sorted(values)
    pos = fraction * (len(ordered) - 1)
    low = math.floor(pos)
    return ordered[low] + (pos - low) * (ordered[math.ceil(pos)] - ordered[low])


def contrast(blocks, arm):
    totals = pooled(blocks)
    cand = totals[arm]
    fixed = strongest(totals)
    bas = totals[fixed]
    scores = cand.metrics()
    def gap(rows, adjustment=0):
        def rate(a):
            count = sum(row[a].loose for row in rows)
            time = sum(row[a].wall + (1 if a == arm else -1) * adjustment * row[a].cells for row in rows)
            return count / time
        return rate(arm) - max(rate(r) for r in FIXED)

    rows = list(blocks.values())
    n = len(rows)
    if n > 5:
        raise ValueError('Enumerate only the predeclared small seed groups')
    single = [gap([row]) for row in rows]
    comparisons = {a: [b[arm].loose / b[arm].wall - b[a].loose / b[a].wall for b in rows] for a in FIXED}
    result = dict(fixed=fixed, rate=scores['whole'], fixed_rate=bas.metrics()['whole'], delta=gap(rows),
                  relative=gap(rows) / bas.metrics()['whole'] if bas.loose else None,
                  seed_wins=sum(d > 0 for d in single), low_time=gap(rows, 1), high_time=gap(rows, -1),
                  sign_p=max(sign_pvalue(ds) for ds in comparisons.values()) if n > 1 else None,
                  holm_p=None,
                  bg_difference=scores['bg_loose_share'] - bas.metrics()['bg_loose_share'],
                  bg_tight_difference=scores['bg_tight_share'] - bas.metrics()['bg_tight_share'])
    for key in ('attributed_rate', 'tight_rate', 'timely_accuracy'):
        other = strongest(totals, key)
        result[key + '_best'] = other
        result[key + '_delta'] = scores[key] - totals[other].metrics()[key]
    result.update(boot_low=None, boot_high=None, omit_low=None, omit_high=None)
    if n > 1:
        boot = [gap(draw) for draw in itertools.product(rows, repeat=n)]
        omit = [gap(rows[:i] + rows[i+1:]) for i in range(n)]
        result.update(boot_low=quantile(boot, .025), boot_high=quantile(boot, .975),
                      omit_low=min(omit), omit_high=max(omit))
    return result


def adjust(rows):
    """Holm multiplicity adjustment without an independence assumption between contrasts."""
    rows = [row for row in rows if row['sign_p'] is not None]
    high = 0.
    for i, row in enumerate(sorted(rows, key=lambda r: r['sign_p'])):
        high = max(high, (len(rows) - i) * row['sign_p'])
        row['holm_p'] = min(1., high)


def write_csv(path, rows):
    with path.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def run(output):
    if output.exists():
        raise FileExistsError(output)
    series = {name: load_series(paths) for name, paths in SOURCES.items()}
    comparisons, cells, totals, ranges = [], [], [], {}
    earlier_limits, earlier = series['A100-cross']
    if earlier_limits != series['A100-v3'][0]:
        raise ValueError('A100 calibration mismatch')
    transfer = table_from_history(earlier['light'], earlier['contended'],
                                  sorted(earlier['light'].keys() & earlier['contended'].keys()))
    for study, (limits, episodes) in series.items():
        for label, blocks in episodes.items():
            for seed, row in sorted(blocks.items()):
                for arm, counts in sorted(row.items()):
                    cells.append(dict(study=study, load=label, seed=seed, arm=arm, **asdict(counts)))
        if all(label in episodes for label in CONSTANT):
            light, busy = (episodes[label] for label in CONSTANT)
            paired = paired_episodes(light, busy)
            if paired:
                episodes[PAIRED] = paired
                common = sorted(paired)
                lo, hi = (pooled({s: e[s] for s in common}) for e in (light, busy))
                info = dict(seeds=common, winning_ranges={a: winning_ranges(lo, hi, a)
                                                         for a in ADAPTIVE if a in lo})
                for name, table in [('other_seeds', None), ('earlier_A100', transfer)]:
                    if (not table and len(paired) < 2) or (table and study != 'A100-v3'):
                        continue
                    choices, selected = select_by_load(light, busy, table)
                    lookup = combine(selected.values())
                    info[name] = dict(choices=choices, **asdict(lookup), **lookup.metrics(),
                                      seed_rates={s: c.metrics()['whole'] for s, c in selected.items()})
                ranges[study] = info
        for label, blocks in sorted(episodes.items()):
            key = dict(study=study, load=label, seeds=len(blocks), deadline=limits['loose'])
            for arm, count in pooled(blocks).items():
                totals.append(dict(**key, arm=arm, **asdict(count), **count.metrics()))
                if arm in ADAPTIVE:
                    comparisons.append(dict(**key, arm=arm, **contrast(blocks, arm)))
    for ladder in (True, False):
        adjust([row for row in comparisons if (row['arm'] == LADDER) == ladder])
    output.mkdir(parents=True, exist_ok=False)
    for file, rows in [('cells', cells), ('totals', totals), ('comparisons', comparisons)]:
        write_csv(output / (file + '.csv'), rows)
    meta = dict(code=sha(Path(__file__)), design=sha(STUDY / 'design.md'), paths=SOURCES,
                sources={s: sha(ROOT / s) for paths in SOURCES.values() for s in paths},
                episode_mixtures=ranges)
    (output / 'analysis.json').write_text(json.dumps(meta, indent=2, allow_nan=False) + '\n')
    print(len(cells), 'target-bearing cells,', len(comparisons), 'comparisons')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    run(parser.parse_args().output)
