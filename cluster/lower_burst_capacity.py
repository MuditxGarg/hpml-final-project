"""Freeze paired lower-rate replays, exact repeats and prospective confirmation traces."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import shutil

from capacity_workloads import allocate, output_tokens
from controller_study import read, sha, verify_bundle, write
from long_burst_capacity import DURATION, INTERVAL, SOURCE_SHA, reference_counts, select_windows
from report_capacity_confirmation import read_csv, write_gzip


RATES = ('r600', 'r650')
PEAK = {'r600': 300, 'r650': 325}
TOTAL = {'r600': 2422, 'r650': 2624}
PHASES = tuple(f'interval-{i}' for i in range(1, 13))
FRESH_SEED = 20262110


def rank_subset(items, keep):
    """Drop evenly separated ranks in chronological order without moving a retained event."""
    if not 0 <= keep <= len(items):
        raise ValueError('Cannot select more offers than exist in an interval')
    removed = len(items) - keep
    skip = {(2 * j + 1) * len(items) // (2 * removed) for j in range(removed)}
    return [item for i, item in enumerate(items) if i not in skip]


def lower_reference(counts, rate):
    peak = counts.index(max(counts))
    values = allocate(TOTAL[rate] - PEAK[rate], counts[:peak] + counts[peak + 1:])
    values.insert(peak, PEAK[rate])
    if max(values) != PEAK[rate] or sum(values) != TOTAL[rate]:
        raise ValueError('Unexpected reference peak or total')
    return values


def make_trace(base, events, rate, cost, source):
    background_work = sum(output_tokens(e) for e in events if e['stream'] == 'background')
    targets = sum(e['stream'] == 'target' for e in events)
    share = targets * cost / (targets * cost + background_work)
    warmup = [e for e in base['events'] if not e['measured']]
    return dict(base, experiment='Lower L40S burst capacity', load_level=rate, recorded_source=source,
                target_count=targets, target_rate=targets / DURATION, predicted_target_share=share,
                events=warmup + events)


def original_traces(base, cost):
    measured = [e for e in base['events'] if e['measured']]
    current = measured
    traces = {}
    for rate in reversed(RATES):
        keep_ids = set()
        for stream in ('background', 'target'):
            parent = Counter(e['phase'] for e in measured if e['stream'] == stream)
            weights = [parent[p] for p in PHASES]
            counts = allocate(round(sum(weights) * PEAK[rate] / 350), weights)
            for phase, n in zip(PHASES, counts):
                group = [e for e in current if e['phase'] == phase and e['stream'] == stream]
                keep_ids.update(e['id'] for e in rank_subset(group, n))
        current = [e for e in current if e['id'] in keep_ids]
        traces[rate] = make_trace(base, current, rate, cost, base['recorded_source'])
    return traces


def reference_rows(rows, groups):
    counts = list(map(len, groups))
    current = groups
    for rate in reversed(RATES):
        current = [rank_subset(group, n) for group, n in zip(current, lower_reference(counts, rate))]
        for group in current:
            for index in group:
                rows[index]['reference_' + rate] = True


def fresh_source(info, ticks, warmup):
    rows = []
    for j, tick in enumerate(ticks):
        offset = tick - info['first_timestamp']
        interval = offset * len(PHASES) // info['source_span_s']
        rows.append(dict(source_row=info['first_row'] + j, source_second=tick, phase=PHASES[interval],
                         offer_s=warmup + DURATION * offset / info['source_span_s']))
    return rows


def ledger(raw_rows):
    return [dict(source_row=int(r['source_row']), source_second=int(r['source_second']), phase=r['phase'],
                 offer_s=float(r['offer_s']), reference_r600=False, reference_r650=False,
                 stream_r600='', stream_r650='', event='', question='', prompt_index='', background_tokens='')
            for r in raw_rows]


def mark_offers(rows, traces):
    by_row = {r['source_row']: r for r in rows}
    for rate, trace in traces.items():
        for e in trace['events']:
            if e['measured']:
                row = by_row[e['source_row']]
                row['stream_' + rate] = e['stream']
                row['event'] = e['id']
                row['question'] = e.get('question_id', '')
                row['prompt_index'] = e.get('prompt_index', '')
                row['background_tokens'] = output_tokens(e) if e['stream'] == 'background' else ''


def remap(traces, info, ticks, cost):
    rows = ledger(fresh_source(info, ticks, traces['r650']['warmup_s']))
    groups = [[i for i, r in enumerate(rows) if r['phase'] == phase] for phase in PHASES]
    ref_counts = reference_counts(list(map(len, groups)))['r700']
    reference_rows(rows, [rank_subset(group, n) for group, n in zip(groups, ref_counts)])
    high = [e for e in traces['r650']['events'] if e['measured']]
    sizes = allocate(len(high), ref_counts)
    slots = [rows[i] for group, n in zip(groups, sizes) for i in rank_subset(group, n)]
    new_offers = {e['id']: dict(e, source_row=r['source_row'], at_s=r['offer_s'], phase=r['phase'])
                  for e, r in zip(high, slots, strict=True)}
    updated = {}
    for rate, trace in traces.items():
        measured = [new_offers[e['id']] for e in trace['events'] if e['measured']]
        updated[rate] = make_trace(trace, measured, rate, cost, dict(name='BurstGPT', **info))
    mark_offers(rows, updated)
    return updated, rows


def freeze_lane(root, name, template, traces, order, study, *, peaks=PEAK, totals=TOTAL):
    lane = root / name
    inp = lane / 'inputs'
    (inp / 'traces').mkdir(parents=True)
    for name_in in ('source', 'cluster'):
        shutil.copytree(template / name_in, inp / name_in, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name_in in ('questions.json', 'gold.json', 'calibration.json'):
        shutil.copyfile(template / name_in, inp / name_in)
    shutil.copyfile(root / 'design.md', inp / 'design.md')
    protocol = read(template / 'protocol.json')
    seed, = protocol['seeds']
    blocks = [dict(tag=f'{seed}-{rate}-s10', load=rate, seed=seed, share=10, order=['immediate']) for rate in order]
    protocol.update(blocks=blocks, loads={k: dict(reference_peak_rps=peaks[k] / INTERVAL,
                                                   reference_mean_rps=totals[k] / DURATION) for k in order})
    write(inp / 'protocol.json', protocol)
    trace_hashes = {}
    for block in blocks:
        rate = block['load']
        path = inp / 'traces' / (block['tag'] + '.json')
        write(path, traces[rate])
        trace_hashes[rate] = sha(path)
    files = {str(f.relative_to(inp)): sha(f) for f in sorted(inp.rglob('*')) if f.is_file()}
    write(inp / 'SHA256.json', files)
    verify_bundle(inp)
    write(lane / 'study.json', dict(root=str(lane), assets=study['assets']))
    return dict(lane=name, seed=seed, order=order, trace_sha256=trace_hashes, input_sha256=sha(inp / 'SHA256.json'))


def prepare(study):
    root, parent, dest = (Path(study[k]) for k in ('root', 'previous', 'curated_output'))
    registry = read(parent / 'protocol.json')
    verification = parent / 'verified-results/verification.json'
    source_csv = parent / 'source-arrivals.csv.gz'
    if (read(verification)['status'] != 'verified' or sha(source_csv) != registry['schedule_sha256']
            or registry['source_sha256'] != SOURCE_SHA):
        raise ValueError('Previous experiment or arrival schedule has changed')
    original = read_csv(source_csv)
    old = [entry['source'] for entry in registry['pairs']]
    excluded = [(w['first_row'], w['last_row']) for w in old]
    fresh = select_windows(parent / 'downloads/burstgpt-1.csv', excluded=excluded, seed_base=FRESH_SEED)
    shutil.copyfile(dest / 'design.md', root / 'design.md')
    shutil.copyfile(Path(__file__), root / 'preparation.py')
    shutil.copyfile(Path(__file__).with_name('long_burst_capacity.py'), root / 'window-selection.py')
    lanes, panels, all_rows = [], [], []
    for i, (previous, (info, ticks)) in enumerate(zip(registry['pairs'], fresh, strict=True), 1):
        template = parent / previous['lane'] / 'inputs'
        verify_bundle(template)
        if sha(template / 'SHA256.json') != previous['input_sha256']:
            raise ValueError('Sealed parent bundle changed')
        p = read(template / 'protocol.json')
        block, = [b for b in p['blocks'] if b['load'] == 'r700']
        base = read(template / 'traces' / (block['tag'] + '.json'))
        traces = original_traces(base, p['target_cost'])
        native = [r for r in original if r['lane'] == previous['lane']]
        rows = ledger(native)
        reference_rows(rows, [[j for j, r in enumerate(native) if r['phase'] == phase and r['reference_r700'] == 'True']
                              for phase in PHASES])
        mark_offers(rows, traces)
        new_traces, new_rows = remap(traces, info, ticks, p['target_cost'])
        for family, group in [('original', rows), ('fresh', new_rows)]:
            all_rows.extend(dict(family=family, excerpt=i, **r) for r in group)
        panels.append(dict(excerpt=i, seed=block['seed'], parent_input_sha256=previous['input_sha256'],
                           original=previous['source'], fresh=info))
        order = list(RATES) if i in (1, 4) else list(reversed(RATES))
        for rep, serving_order in ((1, order), (2, order[::-1])):
            name = f'original-{i}-rep-{rep}'
            entry = freeze_lane(root, name, template, traces, serving_order, study)
            lanes.append(dict(family='original', excerpt=i, repetition=rep, **entry))
        for rate in order:
            name = f'fresh-{i}-{rate}'
            entry = freeze_lane(root, name, template, new_traces, [rate], study)
            lanes.append(dict(family='fresh', excerpt=i, repetition=1, **entry))
    output = root / 'source-arrivals.csv.gz'
    write_gzip(output, all_rows)
    write(root / 'protocol.json', dict(registered_utc=datetime.now(timezone.utc).isoformat(), rates=RATES,
          deadline_s=registry['deadline_s'], warmup_s=45, measurement_s=DURATION, interval_s=INTERVAL,
          source_url=registry['source_url'], source_sha256=SOURCE_SHA, schedule_sha256=sha(output),
          preparation_sha256=sha(root / 'preparation.py'), selector_sha256=sha(root / 'window-selection.py'),
          design_sha256=sha(root / 'design.md'), parent_protocol_sha256=sha(parent / 'protocol.json'),
          parent_verification_sha256=sha(verification), panels=panels, lanes=lanes))
    print(f'Froze {len(lanes)} allocations, including conditional confirmation inputs, across {len(all_rows)} source rows.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    prepare(read(parser.parse_args().study))
