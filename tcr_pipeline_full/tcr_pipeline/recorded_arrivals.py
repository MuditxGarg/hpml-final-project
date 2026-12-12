"""Build a matched block from a frozen sequence of recorded invocation times."""
import math
import random

from matched_serving import generate_trace


def recorded_phases(light_rate, warmup, duration, quarters):
    if type(quarters) is not int or quarters < 1:
        raise ValueError('A recorded workload needs a positive number of measurement intervals')
    phases = [dict(phase='warmup', rate_label='light', rate_rps=light_rate, start_s=0., end_s=warmup)] if warmup else []
    for i in range(quarters):
        phases.append(dict(phase=f'interval-{i + 1}', rate_label='recorded', rate_rps=None,
                           start_s=warmup + i * duration / quarters, end_s=warmup + (i + 1) * duration / quarters))
    return phases


def recorded_block(ctx, seed, warmup):
    plan = ctx['recorded_arrivals']
    block = plan['blocks'][str(seed)]
    phases = ctx['schedules']['recorded']
    duration, budget = ctx['duration'], ctx['budget']
    prompts, lengths = ctx['background'], ctx['lengths'][str(budget)]
    expected = {(0, 0), *ctx['actions'], *ctx['by_name']}
    order = [tuple(item) if isinstance(item, list) else item for item in block['order']]
    if len(order) != len(expected) or set(order) != expected:
        raise ValueError('Recorded cell order must contain the control and each condition once')

    light = ctx['rates']['light']
    trace = generate_trace({str(budget): lengths}, prompts, seed, light if warmup else 0, 0, 0, warmup or duration, 1)
    for event in trace['events']:
        event.update(id='warmup-' + event['id'], measured=False, phase='warmup', phase_rate='light')
    prompt_rng = random.Random(f'{seed}:recorded:prompt')
    length_rng = random.Random(f'{seed}:recorded:length')
    allowed = {q['id'] for q in ctx['questions']}
    seen = set()
    previous = -1.
    for i, (fraction, question) in enumerate(block['arrivals']):
        if not math.isfinite(fraction) or not 0 <= fraction < 1 or fraction < previous:
            raise ValueError('Recorded arrival offsets must increase within the measurement window')
        previous = fraction
        phase = phases[int(bool(warmup)) + int(fraction * plan['measurement_intervals'])]
        event = dict(id=f'recorded-{i}', at_s=warmup + fraction * duration, measured=True,
                     phase=phase['phase'], phase_rate='recorded')
        if question is None:
            event.update(stream='background', prompt_index=prompt_rng.randrange(len(prompts)),
                         lengths={str(budget): [length_rng.choice(lengths)]})
        else:
            if question not in allowed or question in seen:
                raise ValueError('Unknown or duplicate target in a recorded block')
            seen.add(question)
            event.update(stream='target', question_id=question)
        trace['events'].append(event)
    if len(seen) != plan['targets_per_block']:
        raise ValueError('The recorded block target count differs from the plan')
    trace.update(experiment='Recorded invocation timing, synthetic background payloads and real scored target answers',
                 background_rate=None, target_rate=ctx['target_rate'], warmup_s=warmup, duration_s=duration,
                 target_count=len(seen), schedule=phases, recorded_source=plan['source'],
                 background_arrival_definition='Recorded invocation offsets rescaled uniformly within the block; light Poisson warm-up',
                 target_arrival_definition='Preassigned slots in the common recorded arrival stream')
    return trace, order
