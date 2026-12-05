"""Audit paired cache measurements and any target panels served in the second allocation."""
import argparse
import math
from pathlib import Path
import shutil
from statistics import mean

from controller_report import phase_background, save_csv
from controller_study import read, sha, verify_bundle, write
from pressure_workload import queue_evidence, qualifies
from report_cap_ablation import collect, interval, json_rows
from report_midpoint import validate_allocation
from report_queued_midpoint import ACTIONS, BLIND, CAP, QUEUE, STD, audit_controls, summarize


def background(cell, trace, seconds, factor, seed):
    summary = read(cell/'summary.json')
    jobs = json_rows(cell/'jobs.jsonl')
    telemetry = json_rows(cell/'server.jsonl')
    if len(jobs) != len(trace['events']) or any(any(j.get(k) != v for k,v in e.items()) for j,e in zip(jobs, trace['events'])):
        raise ValueError('Cache pair differs from frozen background replay')
    if any(j['status'] != 'not_offered_control' for j in jobs if j['stream'] == 'target'):
        raise ValueError('Unexpected target during a background measurement')
    bg = [r for r in jobs if r['stream']=='background' and r['measured']]
    phases = queue_evidence(telemetry, trace['schedule'])
    if phases != summary['phases'] or qualifies(phases, bg) != summary['qualified'] or len(bg) != summary['offered']:
        raise ValueError('Background telemetry or coverage mismatch')
    details = []
    for v in phases:
        cohort = [j for j in bg if j['phase'] == v['phase']]
        details.append(dict(seed=seed,cache_factor=factor,**v,**phase_background(cohort,seconds)))
    profile = summary['profile']
    start, end = trace['warmup_s'], trace['warmup_s'] + trace['duration_s']
    gauges = [x['metrics'] for x in telemetry if start <= x['at_s'] < end and 'metrics' in x]
    def highest(k):
        return max((g[k] for g in gauges if k in g),default=None)
    row = dict(seed=seed, cache_factor=factor, offers=len(bg), completed=sum(r['status']=='completed' for r in bg),
               timely=sum(v['within_loose'] for v in details), missed_quarters=sum(not v['meets_loose'] for v in details),
               max_waiting=highest('vllm:num_requests_waiting'), max_running=highest('vllm:num_requests_running'),
               peak_kv=highest('vllm:kv_cache_usage_perc'), preemptions=profile['server']['counters']['preemptions'],
               mean_power_w=profile['gpu']['power.draw']['mean'], mean_memory_mib=profile['gpu']['memory.used']['mean'])
    return row, details


def cache_results(raw, inputs, execution, protocol, limit):
    rows, phases, contrasts = [], [], []
    for seed in execution.get('cache_pairs', []):
        trace = read(inputs/f'cache-trace-{seed}.json')
        order = protocol['cache_orders'][protocol['cache_seeds'].index(seed)]
        pair = {}
        for factor in order:
            cell = raw/f'cache-{seed}-x{factor}'
            cmd = read(raw/(cell.name+'-server')/'command.json')
            if int(cmd[cmd.index('--kv-cache-memory-bytes')+1]) != 6_383_992_832*factor:
                raise ValueError('Wrong cache setting in server command')
            server_log = (raw/(cell.name+'-server')/'server.log').read_text().replace(',', '')
            if f'GPU KV cache size: {55_664*factor} tokens' not in server_log:
                raise ValueError('Live server cache capacity was not verified')
            row, sub = background(cell, trace, limit, factor, seed)
            rows.append(row)
            phases.extend(sub)
            pair[factor] = row, [v['unconditional_p95_s'] for v in sub if v['pressure']]
        std, short = pair[1], pair[2]
        if std[0]['offers'] != short[0]['offers']:
            raise ValueError('Different denominators in cache pair')
        tails = std[1] + short[1]
        contrasts.append(dict(seed=seed, timely_fraction_gap=(short[0]['timely']-std[0]['timely'])/std[0]['offers'],
                              mean_pressure_p95_gap_s=mean(short[1])-mean(std[1]) if all(t is not None for t in tails) else None))
    return rows, phases, contrasts


def combined_targets(parent, root, out, added, selected):
    bundle = Path(parent['bundle'])
    primary_root = Path(parent['root'])
    if not added:
        return None
    data, signals, decisions = [], [], []
    for raw in (primary_root, root):
        collected = collect(raw, bundle, actions=ACTIONS, layout_path=selected)
        phase, actions, _ = audit_controls(raw, bundle, collected)
        data.append(collected)
        signals.extend(phase)
        decisions.extend(actions)
    if added != data[1]['seeds'] or set(data[0]['seeds']) & set(added):
        raise ValueError('Continuation seed membership differs from serving manifests')
    pooled = {key: data[0][key] + data[1][key] for key in data[0]}
    result = summarize(read(bundle/'protocol.json'), pooled, signals, decisions)
    # The registered primary decision belongs to the original single allocation.
    result.pop('primary_checks', None)
    result.pop('qualifies', None)
    result.update(scope='supplementary across-session comparison', first_allocation_seeds=data[0]['seeds'], second_allocation_seeds=added)
    write(out/'across-session.json', result)
    save_csv(out/'across-session-targets.csv', pooled['targets'])
    save_csv(out/'across-session-cells.csv', pooled['cells'])
    return result


def report(study):
    root, inputs, out = (Path(study[k]) for k in ('root','inputs','curated_output'))
    out.mkdir(parents=True, exist_ok=True)
    verify_bundle(inputs)
    for name in ('cache-design.md','continuation-design.md','protocol.json','SHA256.json'):
        shutil.copyfile(inputs/name, out/name)
    acct = validate_allocation(root,out)
    parent = read(study['parent_study'])
    raw = root/'attempt-1'
    execution = read(raw/'execution.json') if (raw/'execution.json').exists() else {}
    protocol = read(inputs/'protocol.json')
    limit = read(inputs/'calibration.json')['latency_targets_s'][-1]
    for f in ('hardware.json','execution.json'):
        if (raw/f).exists():
            shutil.copyfile(raw/f, out/f)
    for seed in execution.get('qualified_pilots', []):
        directory = raw/f'pilot-{seed}'
        background(directory, read(inputs/f'pilot-trace-{seed}.json'), limit, 1, seed)
        if not read(directory/'summary.json')['qualified']:
            raise ValueError('A reported passing continuation pilot failed its audit')
    added = execution.get('completed_seeds', [])
    if added and execution['qualified_pilots'] != protocol['pilot_seeds']:
        raise ValueError('Continuation served targets without both passing pilots')
    across = combined_targets(parent, root, out, added, inputs/'selected-arrivals.json')
    cells, phases, contrasts = cache_results(raw, inputs, execution, protocol, limit)
    save_csv(out/'cache-cells.csv', cells)
    save_csv(out/'cache-quarters.csv', phases)
    result = dict(status=execution.get('status', acct['State']), job=acct['JobID'], gpu_seconds=int(acct['ElapsedRaw']),
                  additional_target_seeds=added, cache_pairs=contrasts, cache_cells=cells, missing_panels_at_start=execution.get('missing_panels'),
                  inputs_sha256=sha(inputs/'SHA256.json'), included_sessions=2 if across else 1)
    lines = ['# L40S follow-up', '', f'Slurm job {acct["JobID"]} used {result["gpu_seconds"]/3600:.2f} GPU-hours. '
             f'It completed {len(added)} additional matched target panels and {len(contrasts)} paired background cache tests.', '']
    if across:
        lines += [f'Together, the allocations measured {across["questions"]} distinct questions and {across["target_offers"]:,} target offers. '
                  'Each panel compared all five strategies within one session. Across-session estimates are supplementary.', '',
                  '| Comparison | Target efficiency change (%) | Timely accuracy change (points) | Whole-server goodput change (%) |',
                  '|---|---:|---:|---:|']
        for key, label in [(CAP+' minus '+STD,'1,536 versus 2,048'), (QUEUE+' minus '+BLIND,'Queue-aware versus load-blind')]:
            e = across['effects'][key]
            lines.append(f'| {label} | {interval(e["relative_efficiency_gain"],100,1)} | {interval(e["timely_quality_gap"],100,1)} | '
                         f'{interval(across["whole_cell_changes"][key],100,1)} |')
        lines.extend(['', '[Across-session results](across-session.json) · [Paired offers](across-session-targets.csv)', ''])
    if contrasts:
        totals = [[c for c in cells if c['cache_factor']==f] for f in (1,2)]
        count = [sum(c['timely'] for c in arm) for arm in totals]
        n = sum(c['offers'] for c in totals[0])
        result['pooled_timely_gap'] = (count[1]-count[0])/n
        delay = [p['mean_pressure_p95_gap_s'] for p in contrasts]
        result['mean_pressure_p95_gap_s'] = mean(delay) if all(d is not None for d in delay) else None
        values = [c['timely_fraction_gap'] for c in contrasts]
        result['timely_gap_range'] = [min(values),max(values)]
        lines.extend([f'Doubling the KV cache changed background deliveries within {limit:.2f} seconds from {count[0]:,}/{n:,} to '
                      f'{count[1]:,}/{n:,}, a change of {100*result["pooled_timely_gap"]:+.1f} points. The changes by seed ranged from '
                      f'{100*min(values):+.1f} to {100*max(values):+.1f} points.', '',
                      '| Seed | Cache tokens | Timely / offered | Background p95 misses | Peak waiting | Peak running | Preemptions | Mean GPU power (W) | GPU memory (MiB) |',
                      '|---:|---:|---:|---:|---:|---:|---:|---:|---:|'])
        def fmt(n):
            return 'unavailable' if n is None or not math.isfinite(n) else f'{n:.0f}'
        for c in cells:
            lines.append(f'| {c["seed"]} | {55_664*c["cache_factor"]:,} | {c["timely"]}/{c["offers"]} | {c["missed_quarters"]}/4 | '
                         f'{fmt(c["max_waiting"])} | {fmt(c["max_running"])} | {fmt(c["preemptions"])} | {fmt(c["mean_power_w"])} | {fmt(c["mean_memory_mib"])} |')
        lines.extend(['','[Cache measurements](cache-cells.csv) · [Paired quarters](cache-quarters.csv)', ''])
    lines.append('[Cache design](cache-design.md) · [Continuation design](continuation-design.md) · [Slurm accounting](slurm-accounting.txt)')
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    write(out/'result.json', result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('study', type=Path)
    report(read(p.parse_args().study))
