"""Screen cheap-then-deep retries using the matched fixed-action measurements."""
import argparse
import hashlib
import json
from pathlib import Path


def paired_jobs(records, schedule):
    actions = {0: {}, 2048: {}}
    for row in records:
        budget = row['budget']
        if row['rate'] != schedule or row['policy'] or row['n'] != 1 or budget not in actions:
            continue
        key = row['seed'], row['question']
        if key in actions[budget]:
            raise ValueError(f'Duplicate fixed-action record for {key} and budget {budget}')
        actions[budget][key] = row
    cheap, deep = actions[0], actions[2048]
    if not cheap or cheap.keys() != deep.keys():
        raise ValueError('The two fixed actions must cover the same nonempty set of questions and seeds')
    for key in sorted(cheap):
        first, second = cheap[key], deep[key]
        if first.get('phase') != second.get('phase') or first['job'] != 1 or second['job'] != 1:
            raise ValueError(f'Mismatched phase or denominator for {key}')
        yield first, second


def screen(jobs, deadline):
    triggers = []
    timely = sum(cheap['correct_loose'] for cheap, _ in jobs)
    cost = sum(cheap['gpu_s'] for cheap, _ in jobs)
    for cheap, deep in jobs:
        if cheap['status'] != 'no_answer':
            continue
        first, second = cheap['latency_s'], deep['latency_s']
        serial = first + second if first is not None and second is not None else None
        triggers.append(dict(seed=cheap['seed'], question=cheap['question'], phase=cheap.get('phase'),
                             cheap_latency_s=first, deep_latency_s=second, serial_latency_s=serial,
                             deep_correct=deep['correct'], deep_gpu_s=deep['gpu_s'],
                             cheap_finished_in_time=first is not None and first <= deadline,
                             serial_rescue=bool(deep['correct'] and serial is not None and serial <= deadline)))
    rescues = sum(row['serial_rescue'] for row in triggers)
    extra_cost = sum(row['deep_gpu_s'] for row in triggers)
    return dict(jobs=len(jobs), questions=len({cheap['question'] for cheap, _ in jobs}),
                no_answer_triggers=len(triggers), cheap_timely_correct=timely,
                retries_started_by_deadline=sum(row['cheap_finished_in_time'] for row in triggers),
                deep_correct_if_retried=sum(row['deep_correct'] for row in triggers),
                zero_added_delay_rescues=sum(row['cheap_finished_in_time'] and row['deep_correct'] for row in triggers),
                serial_rescues=rescues, estimated_timely_correct=timely + rescues,
                cheap_attributed_gpu_s=cost, additional_attributed_gpu_s=extra_cost,
                cheap_efficiency=timely / cost if cost else None,
                estimated_efficiency=(timely + rescues) / (cost + extra_cost) if cost + extra_cost else None), triggers


def analyze(directory, schedule):
    scored = (directory / 'scored.jsonl').read_bytes()
    summary = (directory / 'summary.json').read_bytes()
    deadline = json.loads(summary)['latency_targets_s']['loose']
    jobs = list(paired_jobs((json.loads(line) for line in scored.splitlines() if line), schedule))
    pooled, triggers = screen(jobs, deadline)
    seeds = sorted({cheap['seed'] for cheap, _ in jobs})
    return dict(method='Retry with fixed depth when the cheap job finishes with status no_answer. Add both observed '
                       'latencies and both token-attributed costs for each retry. The zero-added-delay calculation '
                       'allows a correct deep answer immediately after cheap finishes. Job counts include all arrivals.',
                scope='Descriptive replay from separate fixed-action cells. Queue effects, prefix reuse and server '
                      'interference of the combined policy require live measurement.',
                schedule=schedule, loose_deadline_s=deadline, serving_seeds=seeds, pooled=pooled,
                per_seed={seed: screen([pair for pair in jobs if pair[0]['seed'] == seed], deadline)[0] for seed in seeds},
                triggers=triggers, sources={'scored.jsonl': hashlib.sha256(scored).hexdigest(),
                                            'summary.json': hashlib.sha256(summary).hexdigest()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Directory containing scored.jsonl and summary.json')
    parser.add_argument('--schedule', default='square')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.directory, args.schedule)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result['pooled'], indent=2))
