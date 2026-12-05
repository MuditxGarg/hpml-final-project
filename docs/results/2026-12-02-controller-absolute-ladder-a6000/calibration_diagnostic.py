"""Compare the two earlier A6000 calibrations with the absolute-rate experiment."""
from pathlib import Path
import csv
from datetime import datetime
import hashlib
import json
import re
import statistics
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parent
REPO = OUT.parents[2]
RAW = REPO / 'evaluation-results'
SOURCES = [
    ('Earlier comparison', RAW / 'controller-width-ablation-20261202T062010Z/attempt-1'),
    ('Failed replication', RAW / 'controller-three-seed-replication-20261202T093446Z/attempt-1'),
    ('Absolute ladder', RAW / 'controller-absolute-ladder-20261202T134140Z/attempt-1'),
]


def write_csv(path, records):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def gather():
    signature = None
    bursts, latencies, rates, inputs = [], [], [], {}
    for label, attempt in SOURCES:
        cal = attempt / 'calibration'
        def load(path):
            data = path.read_bytes()
            inputs[str(path.relative_to(REPO))] = hashlib.sha256(data).hexdigest()
            return data
        result = json.loads(load(cal / 'calibration.json'))
        if result['status'] == 'running':
            raise ValueError('The sustained ladder is still running')
        node = result['hardware_user_supplied']['hostname']
        for rung in result['rungs']:
            rates.append(dict(experiment=label, node=node, rate=rung['rate_rps'], idle=result['idle_p95_s'],
                              p95=rung['latency']['unconditional_p95_upper_s'], stable=rung['stable'],
                              completion=rung['completion_rate'], waiting_fraction=rung['queue']['waiting_positive_fraction'],
                              waiting_max=rung['queue']['waiting_max'], contention=rung['contention_evidence'],
                              selected=('light' if rung['rung'] == result['light_rung'] else
                                        'contended' if rung['rung'] == result['contended_rung'] else '')))
        for name in (['anchor'] if result['anchor'] else ['diagnostic-burst-1', 'diagnostic-burst-2']):
            measure = json.loads(load(cal / (name + '.json')))
            rows = [json.loads(line) for line in load(cal / (name + '.jsonl')).splitlines()]
            observed = sorted((r['id'], r['at_s'], r['prompt_index'], r['lengths']['1024'][0],
                               r['parts'][0]['completion_tokens']) for r in rows)
            if len(observed) != 64 or any(r['status'] != 'completed' for r in rows):
                raise ValueError('Incomplete diagnostic burst')
            if signature is not None and observed != signature:
                raise ValueError('Diagnostic bursts have different requests')
            signature = observed
            times = [r['latency_s'] for r in rows]
            bursts.append(dict(experiment=label, node=node, burst=name, tokens=sum(x[-1] for x in observed),
                               elapsed_s=measure['elapsed_s'], requests_per_s=measure['requests_per_s'],
                               median_latency_s=statistics.median(times),
                               max_dispatch_lag_ms=1000*max(r['dispatch_lag_s'] for r in rows)))
            latencies.extend(dict(experiment=label, burst=name, request=r['id'], latency_s=r['latency_s'],
                                  dispatch_lag_s=r['dispatch_lag_s']) for r in rows)
    return rates, bursts, latencies, inputs


def server_evidence():
    local = ZoneInfo('America/New_York')
    evidence = []
    for label, attempt in SOURCES:
        cal = attempt / 'calibration'
        windows = []
        for name in ('anchor', 'diagnostic-burst-1', 'diagnostic-burst-2'):
            path = cal / (name + '.json')
            if not path.exists():
                continue
            d = json.loads(path.read_text())
            end = d.get('finished_unix_s', path.stat().st_mtime)
            start = d.get('started_unix_s', end - d['elapsed_s'])
            windows.append((name, start, end))
        with (attempt / 'server.log').open() as f:
            for line in f:
                if 'JIT compilation during inference:' not in line and 'Avg prompt throughput:' not in line:
                    continue
                line = re.sub(r'\x1b\[[0-9;]*m', '', line).strip()
                stamp = re.search(r'\b(\d{2}-\d{2} \d{2}:\d{2}:\d{2})\b', line)
                if not stamp:
                    continue
                when = datetime.strptime('2026-' + stamp[1], '%Y-%m-%d %H:%M:%S').replace(tzinfo=local)
                for name, start, end in windows:
                    if int(start) <= when.timestamp() <= int(end):
                        evidence.append(dict(experiment=label, burst=name, at_local=when.isoformat(), message=line))
    write_csv(OUT / 'burst-server-log.csv', evidence)


def explain(rates, bursts):
    current = json.loads((SOURCES[-1][1] / 'calibration/calibration.json').read_text())
    light, heavy = current['light_rate_rps'], current['contended_rate_rps']
    tight, loose = current['latency_targets_s']
    latest = [r for r in rates if r['experiment'] == SOURCES[-1][0]]
    first, repeat = bursts[-2:]
    speedup = 100 * (repeat['requests_per_s'] / first['requests_per_s'] - 1)
    lines = ['# Calibrating a contended load on the A6000', '']
    if light is None or heavy is None:
        lines.append('The wider absolute ladder could not establish both required rates on this GPU.')
    else:
        lines.append(f'The sustained tests selected **{light:g} requests/s for light load** and **{heavy:g} requests/s for contended load**. '
                     f'Idle p95 was {current["idle_p95_s"]:.3f} seconds. The frozen tight and loose targets were {tight:.3f} and {loose:.3f} seconds.')
    lines += ['', '| Offered requests/s | Background p95 (s) | Completed | Peak waiting | Stable | Selected |',
              '|---:|---:|---:|---:|---|---|']
    for row in latest:
        p95 = 'unbounded' if row['p95'] is None else f'{row["p95"]:.3f}'
        lines.append(f'| {row["rate"]:g} | {p95} | {row["completion"]:.1%} | {row["waiting_max"]:g} | '
                     f'{"yes" if row["stable"] else "no"} | {row["selected"] or "—"} |')
    lines += ['', 'The scheduler offered Poisson traffic at each nominal rate. Rates qualify using actual delivery, backlog growth, queue telemetry and failure-aware p95. '
              'The earlier replication topped out at 1.957 requests/s. All seven rates were stable, with zero waiting and p95 at most 10.212 seconds, below its tight threshold of 13.230 seconds. '
              'The absolute ladder extended the offered range while retaining the same acceptance functions. [Rules](../../sustained-calibration.md) · [All three ladders](calibration-rungs.csv)', '',
              '## Why the earlier ladder missed contention', '',
              'All four bursts dispatched the same 64 requests and generated exactly 65,345 tokens per burst. '
              'The earlier studies used the finite-burst rate to scale their sustained ladders. Their proxies differed twofold. On the current server, immediately repeating the burst increased the rate '
              f'by {speedup:.1f}%.', '',
              '| Experiment | Node | Burst wall time | Requests/s | Median request latency | Latest dispatch |',
              '|---|---|---:|---:|---:|---:|']
    for b in bursts:
        name = b['experiment'] if b['burst'] == 'anchor' else ('Current, first burst' if b['burst'].endswith('1') else 'Current, repeated')
        lines.append(f'| {name} | {b["node"]} | {b["elapsed_s"]:.3f} s | {b["requests_per_s"]:.3f} | '
                     f'{b["median_latency_s"]:.3f} s | {b["max_dispatch_lag_ms"]:.1f} ms |')
    lines += ['', 'The server logged sampling-kernel JIT compilation during both earlier bursts. On the slower node, the third warning came six seconds after the first two. '
              'The server reported 0.1 generated tokens/s in an early ten-second sample, then seven waiting requests and 99.7% KV-cache usage later in the burst. '
              'On the current node, all three warnings appeared in the first burst. The repeat showed a higher prefix-cache hit rate. '
              'Warm-up, caching and queue state can all affect the burst. The available observations cannot isolate the cause of the earlier twofold difference. '
              '[Burst measurements](burst-summary.csv) · [Request latencies](burst-latencies.csv) · [Timestamped server samples](burst-server-log.csv)', '',
              '![Sustained latency and empirical burst completion curves](figures/calibration-and-bursts.png)', '',
              'The left panel divides each experiment’s background p95 by its own idle p95. The right panel shows all 64 request latencies from each burst. '
              'Earlier burst windows were reconstructed from file timestamps and elapsed time. The current bursts recorded explicit start and finish times. '
              '[Figure PDF](figures/calibration-and-bursts.pdf) · [Input hashes](calibration-sources.json) · [Plot source](calibration_diagnostic.py)']
    (OUT / 'CALIBRATION.md').write_text('\n'.join(lines) + '\n')


def main():
    rates, bursts, latencies, inputs = gather()
    write_csv(OUT / 'calibration-rungs.csv', rates)
    write_csv(OUT / 'burst-summary.csv', bursts)
    write_csv(OUT / 'burst-latencies.csv', latencies)
    server_evidence()
    (OUT / 'calibration-sources.json').write_text(json.dumps(inputs, indent=2) + '\n')
    explain(rates, bursts)
    colors = {'Earlier comparison': '#7a58a2', 'Failed replication': '#ae4a20', 'Absolute ladder': '#006e74'}
    fig, (ax, cdf) = plt.subplots(1, 2, figsize=(11, 4.4), layout='constrained')
    for label, _ in SOURCES:
        subset = [r for r in rates if r['experiment'] == label and r['p95'] is not None]
        ax.plot([r['rate'] for r in subset], [r['p95']/r['idle'] for r in subset],
                marker='o', ms=4, lw=1.5, color=colors[label], label=label)
        for row in subset:
            if not row['stable']:
                ax.scatter([row['rate']], [row['p95']/row['idle']], marker='x', s=68, color='black', zorder=5)
            if label == 'Absolute ladder' and row['selected']:
                offset = (0, -17) if row['selected'] == 'light' else (-13, 9)
                ax.annotate(row['selected'], (row['rate'], row['p95']/row['idle']), xytext=offset,
                            textcoords='offset points', ha='center', fontsize=8, color=colors[label])
    for ratio in (2, 4):
        ax.axhline(ratio, ls='--', color='#555555', lw=.9)
    ax.set(xlabel='Background rate (requests/s)', ylabel='Background p95 / idle p95', title='Sustained background load')
    ax.legend(fontsize=8, loc='upper left')
    for burst in bursts:
        label, name = burst['experiment'], burst['burst']
        observations = sorted(r['latency_s'] for r in latencies if r['experiment'] == label and r['burst'] == name)
        repeat = name == 'diagnostic-burst-2'
        legend = label if name == 'anchor' else ('Current repeat' if repeat else 'Current first burst')
        cdf.step([0., *observations], [i/len(observations) for i in range(len(observations)+1)],
                 where='post', color=colors[label], ls='--' if repeat else '-', label=legend)
    cdf.set(xlabel='Request latency from burst start (s)', ylabel='Fraction of requests completed',
            title='Same 64 simultaneous requests', ylim=(0, 1.03), xlim=(0, None))
    cdf.legend(fontsize=8, loc='lower right')
    for panel in (ax, cdf):
        panel.spines[['right', 'top']].set_visible(False)
        panel.grid(alpha=.18)
    fig.supxlabel('Dashed horizontal lines mark the tight and loose targets. Crosses mark unstable sustained measurements.', fontsize=9)
    (OUT / 'figures').mkdir(exist_ok=True)
    for ext in ('png', 'pdf'):
        fig.savefig(OUT / 'figures' / ('calibration-and-bursts.' + ext), dpi=175)
    plt.close(fig)


if __name__ == '__main__':
    main()
