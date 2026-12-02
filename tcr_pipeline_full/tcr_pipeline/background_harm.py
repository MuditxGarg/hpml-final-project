"""Harm to the background stream, per entry, from the cells of scored matched real-answer runs.

The primary metric of a matched run counts only the target jobs. On a shared server an entry also changes how
the background requests fare, so this reads, for every cell, the share of background requests that finished
within the tight and the loose latency target, the background p95, and the server's preemptions and KV maximum,
and sets each against the control cell (no target jobs) of the same block. A block with several control cells
(segments) uses their mean.

    python background_harm.py --runs RUN [RUN ...] [--pair kv-switch kv-ladder] --output harm.json

Runs are listed separately and never pooled across machines; pass the runs of one machine and model together.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

FIELDS = ('bg_tight', 'bg_loose', 'bg_p95_s', 'preemptions', 'kv_max', 'target_correct_loose')


def entry_name(cell):
    if cell.get('policy'):
        return cell['policy']
    return 'control' if cell['n'] == 0 else f'({cell["n"]},{cell["budget"]})'


def cell_values(cell):
    jobs = cell['background_jobs']
    return dict(bg_tight=cell['background_within_tight'] / jobs if jobs else None,
                bg_loose=cell['background_within_loose'] / jobs if jobs else None,
                bg_p95_s=cell['background_p95_s'], preemptions=cell['preemptions'], kv_max=cell['kv_cache_max'],
                target_correct_loose=cell['target_correct_loose'])


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def block_rows(runs):
    """One row per (run, block, entry): the cell's values and their differences from the block's control."""
    rows = []
    for run in map(Path, runs):
        cells = json.loads((run / 'summary.json').read_text())['cells']
        blocks = defaultdict(list)
        for cell in cells:
            blocks[cell['block']].append(cell)
        for block, members in sorted(blocks.items()):
            controls = [cell_values(c) for c in members if entry_name(c) == 'control']
            control = {k: mean(c[k] for c in controls) for k in FIELDS} if controls else None
            by_entry = defaultdict(list)
            for cell in members:
                by_entry[entry_name(cell)].append(cell_values(cell))
            for entry, values in sorted(by_entry.items()):
                merged = {k: mean(v[k] for v in values) for k in FIELDS}
                delta = ({f'{k}_minus_control': (merged[k] - control[k] if None not in (merged[k], control[k]) else None)
                          for k in ('bg_tight', 'bg_loose', 'bg_p95_s')} if control else {})
                rows.append(dict(run=str(run), block=block, rate=members[0].get('rate'), seed=members[0].get('seed'), entry=entry,
                                 **merged, **delta))
    return rows


def summarize(rows):
    """Mean over blocks of each value, per (rate, entry), with the number of blocks."""
    groups = defaultdict(list)
    for row in rows:
        groups[(row['rate'], row['entry'])].append(row)
    keys = [k for k in rows[0] if k not in ('run', 'block', 'rate', 'seed', 'entry')] if rows else []
    return [dict(rate=rate, entry=entry, blocks=len(members), **{k: mean(m.get(k) for m in members) for k in keys})
            for (rate, entry), members in sorted(groups.items(), key=lambda item: (str(item[0][0]), item[0][1]))]


def pair(rows, first, second, key='bg_tight'):
    """Per block, `key` of `first` and of `second`, and how many blocks favour `first` (a higher on-time share)."""
    by_block = defaultdict(dict)
    for row in rows:
        by_block[(row['run'], row['block'], row['rate'])][row['entry']] = row[key]
    out = defaultdict(lambda: dict(blocks=[], first_higher=0, total=0))
    for (run, block, rate), entries in sorted(by_block.items()):
        if first in entries and second in entries and None not in (entries[first], entries[second]):
            record = out[rate]
            record['blocks'].append(dict(block=block, run=run, first=entries[first], second=entries[second]))
            record['total'] += 1
            record['first_higher'] += int(entries[first] > entries[second])
    return dict(first=first, second=second, key=key, by_rate=dict(out))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', nargs='+', required=True)
    p.add_argument('--pair', nargs=2, action='append', default=[], metavar=('FIRST', 'SECOND'),
                   help='compare the background share within the tight target of two entries block by block')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    rows = block_rows(args.runs)
    result = dict(runs=args.runs, summary=summarize(rows), pairs=[pair(rows, a, b) for a, b in args.pair], blocks=rows,
                  definitions=dict(bg_tight='share of background requests completed within the tight latency target',
                                   bg_loose='the same within the loose target',
                                   minus_control='difference from the mean of the control cells of the same block'))
    Path(args.output).write_text(json.dumps(result, indent=2) + '\n')
    fmt = lambda v, d=3: '-' if v is None else f'{v:.{d}f}'
    print('| rate | entry | blocks | target correct (loose) | bg within tight | minus control | bg within loose | bg p95 s | preemptions |')
    print('|---|---|---|---|---|---|---|---|---|')
    for r in result['summary']:
        print(f"| {r['rate']} | {r['entry']} | {r['blocks']} | {fmt(r['target_correct_loose'], 1)} | {fmt(r['bg_tight'])} | "
              f"{fmt(r.get('bg_tight_minus_control'))} | {fmt(r['bg_loose'])} | {fmt(r['bg_p95_s'], 1)} | {fmt(r['preemptions'], 0)} |")
    for item in result['pairs']:
        for rate, record in item['by_rate'].items():
            print(f"{item['first']} above {item['second']} (bg within tight), {rate}: {record['first_higher']} of {record['total']} blocks")


if __name__ == '__main__':
    main()
