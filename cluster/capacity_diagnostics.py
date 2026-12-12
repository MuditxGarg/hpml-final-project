"""Align vLLM iteration logs and Linux CPU accounting with sampled generation stalls."""
from datetime import datetime
from functools import lru_cache
import math
from statistics import median
import re

from check_generation_progress import longest_window


ITERATION = re.compile(r'\bINFO\s+(\d\d-\d\d \d\d:\d\d:\d\d).*?\bIteration\((\d+)\):.*?'
                       r'iteration elapsed time:\s*([\d.]+) ms')


def progress(server, gpu, start, end):
    valid = [r['at_s'] for r in server if start <= r['at_s'] < end
             and 'vllm:generation_tokens_total' in r.get('metrics', {})
             and 'vllm:num_requests_running' in r.get('metrics', {})]
    bounds = [start, *valid, end]
    gaps = [b-a for a,b in zip(bounds, bounds[1:])]
    window = longest_window(server, start, end)
    left, right = (window[0][0], window[-1][0]) if window else (None, None)
    span = right-left if window else 0.
    util = [r['gpu']['utilization.gpu'] for r in gpu if window and left <= r['at_s'] <= right
            and (r.get('gpu') or {}).get('utilization.gpu') is not None]
    return dict(samples=len(valid), max_sample_gap_s=max(gaps), gaps_over_2_5s=sum(g>2.5 for g in gaps),
                longest_flat_s=span, start_s=left, end_s=right, observed_recurrence=span>=10,
                min_running=min((r[2] for r in window), default=None), flat_gpu_samples=len(util),
                flat_gpu_median_pct=median(util) if util else None)


def iterations(path, clock):
    # The vLLM log uses the node's local civil time and whole seconds. These are
    # API log timestamps. The independently timed engine duration has ms precision.
    start_epoch = clock['wall_ns']/1e9 - (clock['monotonic_ns']/1e9-clock['monitor_start_monotonic_s'])
    year = datetime.fromtimestamp(start_epoch).year

    @lru_cache(maxsize=512)
    def relative(stamp):
        dates = [datetime.strptime(str(y)+'-'+stamp, '%Y-%m-%d %H:%M:%S').timestamp()
                 for y in (year-1, year, year+1)]
        return min(dates, key=lambda x:abs(x-start_epoch))-start_epoch

    records = []
    with path.open(errors='replace') as stream:
        for line in stream:
            if 'iteration elapsed time:' not in line:
                continue
            matched = ITERATION.search(line)
            if not matched:
                raise ValueError('Cannot parse native vLLM iteration log: '+line[:180])
            stamp, idx, duration = matched.groups()
            records.append(dict(iteration=int(idx), api_log_second_s=relative(stamp), elapsed_ms=float(duration)))
    return records


def timing_window(host, steps, clock, start, end):
    samples = [r for r in host if start <= r['at_s'] <= end]
    if len(samples)<2:
        raise ValueError('Host samples do not span the requested window')
    a, b = samples[0], samples[-1]
    tick = clock['clock_ticks_per_s']
    # Include only steps for which the entire API logging second is in the window.
    within = [r for r in steps if start<=r['api_log_second_s'] and r['api_log_second_s']+1<=end]
    durations = sorted(r['elapsed_ms'] for r in within)
    result = dict(start_s=start, end_s=end, host_first_s=a['at_s'], host_last_s=b['at_s'],
                  host_samples=len(samples), native_iterations=len(within),
                  iteration_p95_ms=durations[math.ceil(.95*len(durations))-1] if durations else None,
                  iteration_max_ms=max(durations, default=None))
    for name in ('EngineCore','APIServer','client'):
        first, last = a['processes'][name], b['processes'][name]
        result[name+'_cpu_s'] = (last['user_ticks']+last['system_ticks']-first['user_ticks']-first['system_ticks'])/tick
        result[name+'_main_runqueue_wait_s'] = (last['main_runqueue_wait_ns']-first['main_runqueue_wait_ns'])/1e9
    return result


def validate_host(host, steps, clock, start, end):
    if set(clock['pids'])!={'APIServer','EngineCore','client'} or len(set(clock['pids'].values()))!=3:
        raise ValueError('Expected three distinct process identities')
    if not host or host[0]['at_s']>start or host[-1]['at_s']<end:
        raise ValueError('Host sampling does not cover the measurement')
    for before,after in zip(host,host[1:]):
        if not before['at_s'] < after['at_s']:
            raise ValueError('Host sampling clock is not strictly increasing')
        for name in clock['pids']:
            for key in ('user_ticks','system_ticks','main_runtime_ns','main_runqueue_wait_ns','main_slices'):
                if after['processes'][name][key]<before['processes'][name][key]:
                    raise ValueError(f'CPU counter decreased: {name}/{key}')
    if not steps or not any(start <= r['api_log_second_s'] <= end for r in steps):
        raise ValueError('No timed engine iterations in the measurement window')
    indexes = [r['iteration'] for r in steps]
    if len(set(indexes))!=len(indexes):
        raise ValueError('Duplicate native iteration indices')
