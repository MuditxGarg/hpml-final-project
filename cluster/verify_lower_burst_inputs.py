"""Verify the lower-rate inputs against BurstGPT and the archived 7.00 workload."""
import argparse
from collections import Counter
from pathlib import Path

from controller_study import read, sha, verify_bundle, write
from long_burst_capacity import DURATION, INTERVAL, SOURCE_SHA, WINDOW, select_windows
from lower_burst_capacity import FRESH_SEED, PEAK, PHASES, RATES, TOTAL
from report_capacity_confirmation import read_csv


def measured(trace):
    return [event for event in trace['events'] if event['measured']]


def workload(events, cost):
    target = sum(e['stream'] == 'target' for e in events) * cost
    background = sum(e['lengths']['1024'][0] for e in events if e['stream'] == 'background')
    return target + background, target / (target + background)


def payload(event):
    return {k: v for k, v in event.items() if k not in ('source_row', 'at_s', 'phase')}


def verify_inputs(study):
    root, parent, dest = (Path(study[k]) for k in ('root', 'previous', 'curated_output'))
    spec = read(root / 'protocol.json')
    prior = read(parent / 'protocol.json')
    hashes = {'design.md': 'design_sha256', 'preparation.py': 'preparation_sha256',
              'window-selection.py': 'selector_sha256', 'source-arrivals.csv.gz': 'schedule_sha256'}
    if (any(sha(root / f) != spec[key] for f, key in hashes.items())
            or sha(dest / 'design.md') != spec['design_sha256']
            or sha(parent / 'protocol.json') != spec['parent_protocol_sha256']
            or sha(parent / 'verified-results/verification.json') != spec['parent_verification_sha256']
            or spec['source_sha256'] != SOURCE_SHA or spec['rates'] != list(RATES)
            or spec['deadline_s'] != prior['deadline_s'] or len(spec['panels']) != 4 or len(spec['lanes']) != 16):
        raise ValueError('Study identity or provenance differs')
    windows = [s['source'] for s in prior['pairs']]
    ranges = [(w['first_row'], w['last_row']) for w in windows]
    fresh = select_windows(parent / 'downloads/burstgpt-1.csv', excluded=ranges, seed_base=FRESH_SEED)
    rows = read_csv(root / 'source-arrivals.csv.gz')
    if len(rows) != 8 * WINDOW or len({r['source_row'] for r in rows}) != len(rows):
        raise ValueError('Duplicate or missing timestamps across original or held-out excerpts')
    old_clock = read_csv(parent / 'source-arrivals.csv.gz')
    summary, totals, seen_lanes = [], Counter(), set()
    for i, (panel, orig, (info, ticks)) in enumerate(zip(spec['panels'], prior['pairs'], fresh, strict=True), 1):
        previous = parent / orig['lane'] / 'inputs'
        verify_bundle(previous)
        p = read(previous / 'protocol.json')
        old_block, = [b for b in p['blocks'] if b['load'] == 'r700']
        base = read(previous / 'traces' / (old_block['tag'] + '.json'))
        base_events = measured(base)
        warm = [r for r in base['events'] if not r['measured']]
        cost = p['target_cost']
        old_by_id = {e['id']: e for e in base_events}
        old_work, _ = workload(base_events, cost)
        if (panel['original'] != orig['source'] or panel['fresh'] != info or panel['excerpt'] != i
                or panel['parent_input_sha256'] != sha(previous / 'SHA256.json') or panel['seed'] != base['seed']):
            raise ValueError('Source or question panel changed')
        native = [r for r in old_clock if r['lane'] == orig['lane']]
        clocks = {}
        for family, window, times in (('original', panel['original'], [int(r['source_second']) for r in native]),
                                      ('fresh', info, ticks)):
            selected = [r for r in rows if r['family'] == family and r['excerpt'] == str(i)]
            clock = {int(r['source_row']): r for r in selected}
            clocks[family] = clock
            if len(clock) != WINDOW:
                raise ValueError('Incomplete original or held-out clock')
            for j, tick in enumerate(times):
                r = clock[window['first_row'] + j]
                diff = tick - window['first_timestamp']
                if (int(r['source_second']) != tick or r['phase'] != PHASES[diff * 12 // window['source_span_s']]
                        or float(r['offer_s']) != 45 + DURATION * diff / window['source_span_s']):
                    raise ValueError('Offer moved away from its recorded relative timestamp')
            flags = {rate: {k for k, r in clock.items() if r['reference_' + rate] == 'True'} for rate in RATES}
            if not flags['r600'] < flags['r650']:
                raise ValueError('Reference offers are not nested')
            if family == 'original' and not flags['r650'] <= {int(r['source_row']) for r in native if r['reference_r700'] == 'True'}:
                raise ValueError('Reference offer moved from its original source slot')
            for rate, ids in flags.items():
                counts = Counter(clock[k]['phase'] for k in ids)
                if len(ids) != TOTAL[rate] or len(counts) != 12 or max(counts.values()) != PEAK[rate]:
                    raise ValueError('Wrong reference totals or peaks')
        stored = {}
        traces = {}
        orders = list(RATES) if i in (1, 4) else list(reversed(RATES))
        expected = {f'original-{i}-rep-1': ('original', 1, orders),
                    f'original-{i}-rep-2': ('original', 2, orders[::-1]),
                    **{f'fresh-{i}-{rate}': ('fresh', 1, [rate]) for rate in RATES}}
        entries = {e['lane']: e for e in spec['lanes'] if e['excerpt'] == i}
        if entries.keys() != expected.keys():
            raise ValueError('Incomplete screening or confirmation matrix')
        for name, (family, repeat, order) in expected.items():
            entry = entries[name]
            seen_lanes.add(name)
            inp = root / name / 'inputs'
            verify_bundle(inp)
            reg = read(inp / 'protocol.json')
            if (sha(inp / 'SHA256.json') != entry['input_sha256'] or entry['family'] != family
                    or entry['repetition'] != repeat or entry['order'] != order
                    or [b['load'] for b in reg['blocks']] != order or entry['seed'] != base['seed']
                    or any(reg[k] != p[k] for k in ('server_command', 'cache_tokens', 'cache_bytes', 'target_cost',
                                                     'target_cap', 'deadline_s', 'policies', 'seeds'))
                    or any(sha(inp / k) != sha(previous / k) for k in ('gold.json', 'questions.json', 'calibration.json'))):
                raise ValueError('Serving settings, panel or replicate order changed')
            for b in reg['blocks']:
                rate = b['load']
                path = inp / 'traces' / (b['tag'] + '.json')
                t = read(path)
                events = measured(t)
                identity = {e['id']: e for e in events}
                clock = clocks[family]
                marked = {k: r for k, r in clock.items() if r['stream_' + rate]}
                fingerprint = sha(path)
                if (fingerprint != entry['trace_sha256'][rate]
                        or stored.setdefault((family, rate), fingerprint) != fingerprint
                        or (b['seed'], b['share'], b['order']) != (base['seed'], 10, ['immediate'])
                        or t['seed'] != base['seed'] or t['load_level'] != rate or t['prompts'] != base['prompts']
                        or t['schedule'] != base['schedule'] or t['duration_s'] != 600 or t['warmup_s'] != 45
                        or [e for e in t['events'] if not e['measured']] != warm
                        or set(marked) != {e['source_row'] for e in events} or len(marked) != len(events)
                        or len(identity) != len(events) or events != sorted(events, key=lambda e: e['at_s'])):
                    raise ValueError('Trace bytes, order or membership changed')
                for e in events:
                    row = marked[e['source_row']]
                    if (e['at_s'] != float(row['offer_s']) or e['phase'] != row['phase']
                            or e['id'] != row['event'] or e['stream'] != row['stream_' + rate]
                            or (e.get('question_id', ''), str(e.get('prompt_index', ''))) != (row['question'], row['prompt_index'])
                            or (e['stream'] == 'background' and e['lengths']['1024'][0] != int(row['background_tokens']))
                            or payload(e) != payload(old_by_id[e['id']])
                            or (family == 'original' and e != old_by_id[e['id']])):
                        raise ValueError('Timestamp, identity or payload differs from registered workload')
                for stream in ('background', 'target'):
                    count = sum(e['stream'] == stream for e in base_events)
                    if sum(e['stream'] == stream for e in events) != round(count * PEAK[rate] / 350):
                        raise ValueError('Scaled stream count differs')
                work, share = workload(events, cost)
                ratio = work / (old_work * PEAK[rate] / 350)
                if abs(ratio - 1) > .01 or abs(share - .10) > .01:
                    raise ValueError('Workload work or target share outside the registered tolerances')
                totals[family, rate] += len(events)
                traces[family, rate] = events
                if repeat == 1:
                    summary.append(dict(family=family, excerpt=i, load=rate, offers=len(events),
                                        work_ratio=ratio, planned_share=share, trace_sha256=fingerprint))
        for family in ('original', 'fresh'):
            high = {e['id']: e for e in traces[family, 'r650']}
            if any(e != high[e['id']] for e in traces[family, 'r600']):
                raise ValueError('Shared offers differ between rates')
        for rate in RATES:
            if list(map(payload, traces['original', rate])) != list(map(payload, traces['fresh', rate])):
                raise ValueError('Held-out mapping changed payload sequence')
    if len(seen_lanes) != len(spec['lanes']):
        raise ValueError('Duplicate lane')
    return dict(status='verified', protocol_sha256=sha(root / 'protocol.json'), source_rows=len(rows),
                primary_offers={r: totals['original', r] for r in RATES},
                conditional_offers={r: totals['fresh', r] for r in RATES}, workloads=summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    study = read(args.study)
    result = verify_inputs(study)
    write(Path(study['root']) / 'input-check.json', result)
    print({k: v for k, v in result.items() if k != 'workloads'})
