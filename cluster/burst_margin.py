"""Freeze and validate the lower-load crossover, fallback and unseen burst workloads."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import shutil

from capacity_workloads import allocate
from controller_study import read, sha, verify_bundle, write
from long_burst_capacity import DURATION, SOURCE_SHA, WINDOW, reference_counts, select_windows
from lower_burst_capacity import PHASES, freeze_lane, fresh_source, lower_reference, make_trace, rank_subset
from report_capacity_confirmation import read_csv, write_gzip
from report_long_burst_capacity import rolling_peak
from verify_lower_burst_inputs import measured, payload, workload


PEAK = {'r600': 300, 'r550': 275, 'r500': 250}
TOTAL = {'r600': 2422, 'r550': 2220, 'r500': 2018}
FRESH_SEED = 20262210


def require(condition, message):
    if not condition:
        raise ValueError(message)


def subsamples(base, cost):
    original = measured(base)
    groups = defaultdict(list)
    for e in original:
        groups[e['stream'], e['phase']].append(e)
    current = groups
    result = {'r600': base}
    for rate in ('r550', 'r500'):
        chosen = {}
        for stream in ('background', 'target'):
            weights = [len(groups[stream, p]) for p in PHASES]
            counts = allocate(round(sum(weights) * PEAK[rate] / 300), weights)
            for p, n in zip(PHASES, counts, strict=True):
                chosen[stream, p] = rank_subset(current[stream, p], n)
        ids = {e['id'] for group in chosen.values() for e in group}
        events = [e for e in original if e['id'] in ids]
        result[rate] = make_trace(base, events, rate, cost, base['recorded_source'])
        current = chosen
    return result


def reference_sets(groups, six):
    selected = {'r600': six}
    weights = [len(group) for group in six]
    busiest = weights.index(max(weights))
    for rate, previous in (('r550', 'r600'), ('r500', 'r550')):
        counts = allocate(TOTAL[rate] - PEAK[rate], weights[:busiest] + weights[busiest + 1:])
        counts.insert(busiest, PEAK[rate])
        selected[rate] = [rank_subset(group, n) for group, n in zip(selected[previous], counts, strict=True)]
    for rate, bins in selected.items():
        require(sum(map(len, bins)) == TOTAL[rate] and max(map(len, bins)) == PEAK[rate],
                'Reference peak or mean changed at ' + rate)
        require(all(set(a) <= set(b) for a, b in zip(bins, groups, strict=True)), 'Reference escaped source clock')
    return selected


def new_traces(traces, info, ticks, cost):
    rows = fresh_source(info, ticks, traces['r600']['warmup_s'])
    groups = [[i for i, r in enumerate(rows) if r['phase'] == p] for p in PHASES]
    counts = lower_reference(reference_counts(list(map(len, groups)))['r700'], 'r600')
    six = [rank_subset(g, n) for g, n in zip(groups, counts, strict=True)]
    largest = measured(traces['r600'])
    sizes = allocate(len(largest), counts)
    slots = [rows[i] for g, n in zip(groups, sizes, strict=True) for i in rank_subset(g, n)]
    assigned = {e['id']: dict(e, source_row=r['source_row'], at_s=r['offer_s'], phase=r['phase'])
                for e, r in zip(largest, slots, strict=True)}
    result = {}
    for rate, trace in traces.items():
        events = [assigned[e['id']] for e in measured(trace)]
        result[rate] = make_trace(trace, events, rate, cost, dict(name='BurstGPT', **info))
        require([payload(e) for e in events] == [payload(e) for e in measured(trace)], 'New panel payload changed')
    return result, rows, groups, six


def check_and_mark(traces, rows, refs, cost, family, number):
    base = traces['r600']
    full = measured(base)
    warm = [e for e in base['events'] if not e['measured']]
    base_work, _ = workload(full, cost)
    previous = {e['id']: e for e in full}
    lookup = {r['source_row']: r for r in rows}
    require(len(rows) == len(lookup) == WINDOW, 'Source window size changed')
    stats = []
    for rate, trace in traces.items():
        events = measured(trace)
        ids = {e['id'] for e in events}
        work, share = workload(events, cost)
        ratio = PEAK[rate] / 300
        require(len(ids) == len(events) == len({e['source_row'] for e in events})
                and [previous[e['id']] for e in events] == events
                and events == sorted(events, key=lambda e: e['at_s']), 'Nesting, timestamp or order changed')
        require(warm == [e for e in trace['events'] if not e['measured']]
                and (trace['warmup_s'], trace['duration_s']) == (45, DURATION)
                and trace['load_level'] == rate and .09 <= share <= .11
                and abs(work / (ratio * base_work) - 1) <= .01, 'Warmup, token work or MATH share changed')
        streams = Counter(e['stream'] for e in events)
        for stream, n in Counter(e['stream'] for e in full).items():
            require(streams[stream] == round(n * PEAK[rate] / 300), 'Wrong offer count for ' + stream)
        reference = {i for group in refs[rate] for i in group}
        for i, row in enumerate(rows):
            row['reference_' + rate] = i in reference
            row['stream_' + rate] = ''
        for e in events:
            row = lookup[e['source_row']]
            require((row['offer_s'], row['phase']) == (e['at_s'], e['phase']), 'Offer clock differs')
            row['stream_' + rate] = e['stream']
            row['event'] = e['id']
        stats.append(dict(family=family, excerpt=number, rate=rate, offers=len(events),
                          background=streams['background'], target=streams['target'], target_work_share=share,
                          planned_token_work=work, peak_mixed_10s_rps=rolling_peak([e['at_s'] for e in events], 10)))
        previous = {e['id']: e for e in events}
    return stats


def lane_specs(family, number):
    if family == 'new':
        return [(f'new-{number}-r550', 1, ['r550'])]
    if family == 'old' and number in (3, 4):
        order = ['r600', 'r550'] if number == 3 else ['r550', 'r600']
        return [(f'screen-{number}-rep{rep}', rep, rates) for rep, rates in ((1, order), (2, order[::-1]))] + [
            (f'old-{number}-r500-rep{rep}', rep, ['r500']) for rep in (1, 2)]
    return [(f'{family}-{number}-{rate}', 1, [rate]) for rate in ('r550', 'r500')]


def check_files(root, lanes):
    """Read the serialized offers back against the clock ledger and sealed manifests."""
    clock = defaultdict(dict)
    for row in read_csv(root / 'source-arrivals.csv.gz'):
        key = row['family'], int(row['excerpt'])
        clock[key][int(row['source_row'])] = row
    offers = 0
    for lane in lanes:
        inp = root / lane['lane'] / 'inputs'
        verify_bundle(inp)
        protocol = read(inp / 'protocol.json')
        rows = clock[lane['family'], lane['excerpt']]
        require(sha(inp / 'SHA256.json') == lane['input_sha256'] and len(rows) == WINDOW
                and [b['load'] for b in protocol['blocks']] == lane['order']
                and (protocol['cache_tokens'], protocol['target_cap'], protocol['policies']) == (111328, 2048, {'immediate': None}),
                'Serialized serving configuration or schedule changed')
        for block in protocol['blocks']:
            rate = block['load']
            path = inp / 'traces' / (block['tag'] + '.json')
            events = measured(read(path))
            expected = {i for i, row in rows.items() if row['stream_' + rate]}
            require(sha(path) == lane['trace_sha256'][rate] and expected == {e['source_row'] for e in events}
                    and len(expected) == len(events), 'Serialized trace membership mismatch')
            for e in events:
                r = rows[e['source_row']]
                require((e['id'], e['stream'], e['at_s'], e['phase']) ==
                        (r['event'], r['stream_' + rate], float(r['offer_s']), r['phase']), 'Serialized offer mismatch')
            offers += len(events)
    return offers


def prepare(study):
    root, parent = Path(study['root']), Path(study['previous'])
    prior = read(parent / 'protocol.json')
    prior_check = read(parent / 'verified-results/verification.json')
    require(prior_check['status'] == 'verified' and sha(parent / 'protocol.json') == prior_check['registered_sha256']
            and prior['source_sha256'] == SOURCE_SHA and sha(parent / 'source-arrivals.csv.gz') == prior['schedule_sha256'],
            'Archived measurements or schedules changed')
    excluded = [(p[family]['first_row'], p[family]['last_row'])
                for p in prior['panels'] for family in ('original', 'fresh')]
    windows = select_windows(Path(study['source_csv']), excluded=excluded, seed_base=FRESH_SEED)
    source = defaultdict(list)
    for row in read_csv(parent / 'source-arrivals.csv.gz'):
        source[row['family'], int(row['excerpt'])].append(row)
    lanes, clock, stats = [], [], []
    prior_lanes = {l['lane']: l for l in prior['lanes']}
    for number, (info, ticks) in enumerate(windows, 1):
        originals = None
        for family in ('original', 'old', 'new'):
            template_name = f'fresh-{number}-r600' if family == 'old' else f'original-{number}-rep-1'
            template = parent / template_name / 'inputs'
            old = prior_lanes[template_name]
            verify_bundle(template)
            require(sha(template / 'SHA256.json') == old['input_sha256'], 'Archived input mismatch')
            protocol = read(template / 'protocol.json')
            cost = protocol['target_cost']
            block, = [x for x in protocol['blocks'] if x['load'] == 'r600']
            archived = template / 'traces' / (block['tag'] + '.json')
            require(sha(archived) == old['trace_sha256']['r600'], 'Changed archived control')
            if family == 'new':
                traces, rows, groups, six = new_traces(originals, info, ticks, cost)
            else:
                traces = subsamples(read(archived), cost)
                if family == 'original':
                    originals = traces
                native = source['fresh' if family == 'old' else 'original', number]
                rows = [dict(source_row=int(r['source_row']), source_second=int(r['source_second']),
                             offer_s=float(r['offer_s']), phase=r['phase']) for r in native]
                groups = [[i for i, r in enumerate(rows) if r['phase'] == p] for p in PHASES]
                six = [[i for i in g if native[i]['reference_r600'] == 'True'] for g in groups]
            for r in rows:
                r['event'] = ''
            stats.extend(check_and_mark(traces, rows, reference_sets(groups, six), cost, family, number))
            clock.extend(dict(family=family, excerpt=number, **row) for row in rows)
            hashes = {}
            for name, repeat, order in lane_specs(family, number):
                item = freeze_lane(root, name, template, traces, order, study, peaks=PEAK, totals=TOTAL)
                for rate, value in item['trace_sha256'].items():
                    require(hashes.setdefault(rate, value) == value, 'Repeat bytes changed')
                if 'r600' in order:
                    require(item['trace_sha256']['r600'] == sha(archived), 'Control must replay archived bytes')
                lanes.append(dict(family=family, excerpt=number, repetition=repeat, **item))
    require(len(lanes) == 24 and len({r['source_row'] for r in clock}) == 12 * WINDOW == len(clock),
            'Incomplete or overlapping study')
    # Every row must have the same field order when written to CSV.
    output = root / 'source-arrivals.csv.gz'
    write_gzip(output, clock)
    checked_offers = check_files(root, lanes)
    write(root / 'protocol.json', dict(registered_utc=datetime.now(timezone.utc).isoformat(), deadline_s=prior['deadline_s'],
          start_limit=18, reference_counts=TOTAL, reference_peaks=PEAK, new_windows=[w for w, _ in windows],
          source_sha256=SOURCE_SHA, parent_protocol_sha256=sha(parent / 'protocol.json'),
          schedule_sha256=sha(output), design_sha256=sha(root / 'design.md'),
          code_sha256=sha(root / 'reporting/SHA256.json'), runner_sha256=sha(root / 'run.sbatch'), lanes=lanes))
    write(root / 'input-check.json', dict(status='verified', protocol_sha256=sha(root / 'protocol.json'),
          sealed_lanes=len(lanes), disjoint_source_rows=len(clock), checked_offers_across_possible_starts=checked_offers,
          workloads=stats))
    dest = Path(study['curated_output'])
    for name in ('protocol.json', 'input-check.json', 'source-arrivals.csv.gz'):
        shutil.copyfile(root / name, dest / name)
    print(f'Verified {len(lanes)} frozen allocations and {len(clock)} disjoint source rows.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    prepare(read(parser.parse_args().study))
