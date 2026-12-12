"""Describe sampling windows with running requests and an unchanged generation counter."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text())


def checked_samples(root, sources, filename):
    name, = (name for name in sources if name.endswith('/'+filename))
    data = (root/name).read_bytes()
    if hashlib.sha256(data).hexdigest() != sources[name]:
        raise ValueError(f'Telemetry digest differs for {name}')
    return [json.loads(line) for line in data.splitlines()]


def longest_window(samples, start, end):
    previous = None
    current = []
    longest = []
    for sample in samples:
        t = sample['at_s']
        metrics = sample.get('metrics', {})
        count = metrics.get('vllm:generation_tokens_total')
        active = metrics.get('vllm:num_requests_running', 0)
        if count is None or active <= 0 or not start <= t < end:
            previous, current = None, []
            continue
        point = (t, count, active)
        if previous and previous[1] == count and 0 < t-previous[0] <= 2.5:
            if not current:
                current = [previous]
            current.append(point)
            if not longest or t-current[0][0] > longest[-1][0]-longest[0][0]:
                longest = current.copy()
        else:
            current = []
        previous = point
    return longest


def describe(study, label):
    root = Path(study['root'])
    output = Path(study['curated_output'])
    sources = read(output/'raw-sources.json')['cells']
    if read(output/'verification.json')['status'] != 'verified':
        raise ValueError('Expected an independently verified report')
    records = []
    for key, files in sorted(sources.items()):
        tag, arm = key.split('/')
        if arm != 'immediate' or (label == 'historical-7.50' and '-r750-' not in tag):
            continue
        trace = read(root/'inputs/traces'/(tag+'.json'))
        server = checked_samples(root, files, 'server.jsonl')
        gpu = checked_samples(root, files, 'gpu.jsonl')
        start = trace['warmup_s']
        window = longest_window(server, start, start+trace['duration_s'])
        times = [point[0] for point in window]
        gpu_util = [event['gpu']['utilization.gpu'] for event in gpu if times
                    and times[0] <= event['at_s'] <= times[-1]
                    and (event.get('gpu') or {}).get('utilization.gpu') is not None]
        records.append(dict(campaign=label, cell=tag, longest_flat_counter_s=times[-1]-times[0] if times else 0.,
                            start_from_sampler_s=times[0] if times else None,
                            end_from_sampler_s=times[-1] if times else None,
                            server_samples=len(times), constant_generation_tokens=window[0][1] if window else None,
                            min_running_requests=min((p[2] for p in window), default=None),
                            max_running_requests=max((p[2] for p in window), default=None),
                            gpu_samples=len(gpu_util), median_gpu_util_pct=median(gpu_util) if gpu_util else None))
    return records


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path, help='Path to the immediate-capacity study.json')
    study = read(parser.parse_args().study)
    current = describe(study, 'capacity')
    earlier = describe(read(Path(study['previous'])/'study.json'), 'historical-7.50')
    if len(current) != 24 or len(earlier) != 8:
        raise ValueError('Expected 24 live cells and eight historical anchor cells')
    rows = current + earlier
    dest = Path(study['curated_output'])/'generation-progress.csv'
    tmp = dest.with_suffix('.csv.part')
    with tmp.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(dest)
    for row in sorted(rows, key=lambda row: row['longest_flat_counter_s'], reverse=True)[:4]:
        print(row['campaign'], row['cell'], row['longest_flat_counter_s'], row['server_samples'], row['median_gpu_util_pct'])
