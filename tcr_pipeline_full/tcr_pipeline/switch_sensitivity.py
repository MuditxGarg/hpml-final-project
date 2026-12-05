"""Offline sensitivity of a KV-mean switch to its averaging window and limit, on logged matched runs.

Each cell of a matched run logs the server's metrics about once a second. For every target job, this reads the KV usage
samples of its own cell up to the job's arrival and asks which action a switch with window w and limit L would have
chosen: depth while the mean KV usage of the last w seconds is below L, (1,0) otherwise. It reports, per rate (or per
load phase under a time-varying schedule), the share of jobs that would get depth.

It also replays the logged `kv-switch` cells with the frozen window and limit, and counts jobs whose live decision
differs from the replay. Every row should match. A mismatch would mean the live signal and the logged samples disagree.

    python switch_sensitivity.py --runs RUN [RUN ...] --limit 0.4838 [--windows 1 15 30 60 120] [--offsets -0.1 -0.05 0 0.05 0.1] --output out.json

The cells' own actions shape the load the samples show. A replay of a (1,0) cell therefore describes the switch
on the load that (1,0) left, not on the load the switch would have left. Read the shares as properties of the
signal, not as results of a policy.
"""
import argparse
import bisect
import json
from collections import defaultdict
from pathlib import Path

from load_policy import KV_MEAN_WINDOW_S, kv_of

DEPTH = (1, 2048)


def kv_series(path):
    times, values = [], []
    for line in Path(path).read_text().splitlines():
        sample = json.loads(line)
        value = kv_of(sample.get('metrics'))
        if value is not None:
            times.append(sample['at_s'])
            values.append(value)
    return times, values


def mean_before(times, values, at_s, window_s):
    """Mean KV usage of the samples in [newest - window, newest], newest being the last sample at or before at_s, as read_signal does."""
    end = bisect.bisect_right(times, at_s)
    if end == 0:
        return None
    start = bisect.bisect_left(times, times[end - 1] - window_s)
    return sum(values[start:end]) / (end - start)


def jobs(run):
    """(rate or phase level, entry, cell rows of target jobs, KV series) for every non-control cell of a matched run."""
    run = Path(run)
    manifest = json.loads((run / 'manifest.json').read_text())
    for block in manifest['completed']:
        for cell in json.loads((run / block / 'cells.json').read_text()):
            if cell['control']:
                continue
            series = kv_series(run / block / f'{cell["cell"]}-server.jsonl')
            rows = [json.loads(line) for line in (run / block / f'{cell["cell"]}.jsonl').read_text().splitlines()]
            rows = [r for r in rows if r['stream'] == 'target' and r.get('measured')]
            entry = cell.get('policy') or f'({cell["n"]},{cell["budget"]})'
            yield cell['rate_label'], cell.get('schedule'), entry, rows, series


def level(rate, schedule, row):
    """The load level a job is judged at: its rate, or under a schedule the phase it arrived in."""
    return f'{schedule}:{row["phase"]}' if schedule and row.get('phase') else rate


def analyse(runs, limit, windows, offsets, frozen_window=KV_MEAN_WINDOW_S):
    shares = defaultdict(lambda: [0, 0])
    replay = dict(jobs=0, matches=0, mismatches=[])
    for run in runs:
        for rate, schedule, entry, rows, (times, values) in jobs(run):
            for row in rows:
                key_level = level(rate, schedule, row)
                for window in windows:
                    mean = mean_before(times, values, row['at_s'], window)
                    for offset in offsets:
                        tally = shares[(key_level, window, round(offset, 4))]
                        tally[1] += 1
                        tally[0] += int(mean is not None and mean < limit + offset)
                if entry == 'kv-switch' and row.get('policy') == 'kv-switch':
                    mean = mean_before(times, values, row['at_s'], frozen_window)
                    predicted = DEPTH if mean is not None and mean < limit else (1, 0)
                    replay['jobs'] += 1
                    if (row['n'], row['budget']) == predicted:
                        replay['matches'] += 1
                    else:
                        logged = (row.get('policy_signal') or {}).get('kv_mean')
                        replay['mismatches'].append(dict(run=str(run), question=row['question_id'], at_s=row['at_s'],
                                                         live=[row['n'], row['budget']], replay=list(predicted),
                                                         live_kv_mean=logged, replay_kv_mean=mean))
    table = [dict(level=k[0], window_s=k[1], limit=round(limit + k[2], 4), offset=k[2], jobs=v[1], depth_share=v[0] / v[1])
             for k, v in sorted(shares.items())]
    return dict(limit=limit, windows=windows, offsets=offsets, table=table, replay=replay)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', nargs='+', required=True, help='matched runs of one machine; never pool machines')
    p.add_argument('--limit', type=float, required=True, help='the frozen kv_mean_below limit of that machine')
    p.add_argument('--windows', type=float, nargs='+', default=[1., 15., 30., 60., 120.])
    p.add_argument('--offsets', type=float, nargs='+', default=[-.1, -.05, 0., .05, .1])
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    result = analyse(args.runs, args.limit, args.windows, args.offsets)
    Path(args.output).write_text(json.dumps(dict(runs=args.runs, **result), indent=2) + '\n')
    levels = sorted({r['level'] for r in result['table']})
    print('| level | window s | ' + ' | '.join(f'limit {args.limit + o:+.2f}'.replace('+', '') for o in args.offsets) + ' |')
    print('|---|---|' + '---|' * len(args.offsets))
    for lvl in levels:
        for window in args.windows:
            cells = [r for r in result['table'] if r['level'] == lvl and r['window_s'] == window]
            print(f'| {lvl} | {window:g} | ' + ' | '.join(f'{r["depth_share"]:.3f}' for r in sorted(cells, key=lambda r: r['offset'])) + ' |')
    replay = result['replay']
    print(f'replay of live kv-switch decisions: {replay["matches"]} of {replay["jobs"]} match')


if __name__ == '__main__':
    main()
