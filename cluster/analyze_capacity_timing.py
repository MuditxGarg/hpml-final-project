"""Describe paired latency changes for the same background request at two KV cache sizes."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median


COMPONENTS = ('latency_s', 'queue_s', 'scheduled_to_first_s', 'generation_s')


def summarize(path):
    pairs = defaultdict(dict)
    with gzip.open(path, 'rt', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['stage'] not in ('boundary', 'bursts') or row['stream'] != 'background':
                continue
            key = (row['stage'], row['rate'], row['shape'], row['seed'], row['event'])
            cache = int(row['cache'])
            if cache in pairs[key] or row['policy'] != '2048':
                raise ValueError(f'Duplicate cache or unexpected policy for {key}')
            pairs[key][cache] = row

    transitions = defaultdict(Counter)
    reductions = defaultdict(lambda: defaultdict(list))
    for (stage, rate, shape, _, _), pair in pairs.items():
        if set(pair) != {1, 2}:
            raise ValueError('A request is missing its matched cache measurement')
        original, larger = pair[1], pair[2]
        if original['phase'] != larger['phase']:
            raise ValueError('Matched requests belong to different intervals')
        condition = (stage, rate, shape)
        delivery = (original['delivery'], larger['delivery'])
        transitions[condition][delivery] += 1
        if delivery != ('late', 'timely'):
            continue
        for field in COMPONENTS:
            if original[field] and larger[field]:
                reductions[condition][field].append(float(original[field]) - float(larger[field]))

    results = []
    for condition, counts in sorted(transitions.items()):
        stage, rate, shape = condition
        data = reductions[condition]
        results.append(dict(
            stage=stage, rate=rate, shape=shape, matched_requests=sum(counts.values()),
            transitions=[dict(original=a, larger=b, requests=n) for (a, b), n in sorted(counts.items())],
            original_late_larger_timely=counts['late', 'timely'],
            paired_median_reduction_s={field: median(data[field]) if data[field] else None
                                       for field in COMPONENTS},
            valid_pairs={field: len(data[field]) for field in COMPONENTS},
        ))
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('timing_csv_gz', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = dict(
        analysis='Descriptive follow-up to the registered cache comparisons',
        population='Background requests late with the original cache and timely with the larger cache',
        reduction='Original duration minus larger-cache duration for each matched request, then median across requests with valid timestamps',
        source_sha256=hashlib.sha256(args.timing_csv_gz.read_bytes()).hexdigest(),
        analysis_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        conditions=summarize(args.timing_csv_gz),
    )
    args.output.write_text(json.dumps(result, indent=2) + '\n')
