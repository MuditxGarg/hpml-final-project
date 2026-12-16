"""Describe observed action choices and compare with a constant action per workload label."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / '2026-12-16-whole-gpu'
GRID = ('1:0', '4:0', '1:2048')


def table(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pairs(paths):
    """Compare two light-load runs that used depth on all 450 offers."""
    trials = defaultdict(dict)
    for name in paths:
        file = HERE.parent / Path(name).with_name('scored.jsonl')
        for line in file.read_text().splitlines():
            r = json.loads(line)
            arm = r.get('policy') or r['chosen']
            if r['rate'] == 'light' and arm in ('1:2048', 'kv-ladder'):
                if r['chosen'] != '1:2048' or arm in trials[r['seed'], r['question']]:
                    raise ValueError('Different or duplicate action')
                trials[r['seed'], r['question']][arm] = r
    assert len(trials) == 450
    summary = Counter()
    for data in trials.values():
        policy, fixed = data['kv-ladder'], data['1:2048']
        summary['different_tokens'] += int(policy['tokens'] != fixed['tokens'])
        for r, label in [(policy, 'ladder'), (fixed, 'deep')]:
            other = fixed if r is policy else policy
            timely = r['correct'] and r['latency_s'] <= 36
            alternate = other['correct'] and other['latency_s'] <= 36
            summary[label + '_only_36s'] += int(timely and not alternate)
            summary[label + '_only_eventual'] += int(r['correct'] and not other['correct'])
    print('Matched 4080 light', dict(summary))


def run(output):
    if not __debug__:
        raise RuntimeError('Run without -O')
    info = json.loads((AUDIT / 'analysis.json').read_text())
    records = {}
    for study, paths in info['paths'].items():
        for name in paths:
            path = HERE.parent / name
            assert sha(path) == info['sources'][name]
            if path.suffix == '.zip':
                continue  # The recovered action table omits chosen-action counts.
            for row in json.loads(path.read_text())['actions']:
                if row.get('policy') and 'chosen' in row:
                    key = (study, row['rate'], row['policy'])
                    assert key not in records
                    records[key] = row
    cells = {}
    for c in table(AUDIT / 'cells.csv'):
        key = c['study'], c['load'], int(c['seed']), c['arm']
        assert key not in cells
        cells[key] = c
    totals = {(r['study'], r['load'], r['arm']): r for r in table(AUDIT / 'totals.csv')}
    result = []
    for c in table(AUDIT / 'comparisons.csv'):
        study, load, arm = key = (c['study'], c['load'], c['arm'])
        policy = totals[key]
        if load == 'paired-episodes':
            phases = ['light', 'contended']
            seeds = set(info['episode_mixtures'][study]['seeds'])
        else:
            phases = [load]
            seeds = {s for (name, level, s, policy_name) in cells
                     if (name, level, policy_name) == key}
        assert len(seeds) == int(c['seeds'])
        row = dict(study=study, load=load, arm=arm, jobs=policy['jobs'], mode='', other_offers='',
                   policy_hits=policy['loose'], reference_hits='', hit_gap='', eventual_gap='',
                   wall_gap='', rate_gap='', classification='')
        modes, references = [], []
        deviations = 0
        for phase in phases:
            action = records.get((study, phase, arm))
            if action is None:
                row['classification'] = 'missing choices'
                break
            if set(action['seeds']) != seeds:
                row['classification'] = 'mismatched seed coverage'
                break
            counts = action['chosen']
            assert sum(counts.values()) == action['jobs'] == int(totals[study, phase, arm]['jobs'])
            if not set(counts).issubset(GRID):
                row['classification'] = 'unknown choices'
                break
            modal = max(GRID, key=lambda a: counts.get(a, 0))
            modes.append(modal)
            deviations += action['jobs'] - counts[modal]
            references.extend(cells[study, phase, s, modal] for s in sorted(seeds))
        else:
            assert sum(int(r['jobs']) for r in references) == int(policy['jobs'])
            hits = sum(int(r['loose']) for r in references)
            wall = sum(float(r['wall']) for r in references)
            classification = ('varies' if deviations else
                              'one action' if len(set(modes)) == 1 else 'one action per load')
            row.update(mode='|'.join(modes), other_offers=deviations, reference_hits=hits,
                       hit_gap=int(policy['loose']) - hits,
                       eventual_gap=int(policy['eventual']) - sum(int(r['eventual']) for r in references),
                       wall_gap=float(policy['wall']) - wall,
                       rate_gap=float(policy['whole']) - hits/wall, classification=classification)
        result.append(row)
    pairs(info['paths']['4080-constant'])
    print(Counter(r['classification'] for r in result))
    with output.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(result[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(result)


if __name__ == '__main__':
    run(Path(sys.argv[1]))
