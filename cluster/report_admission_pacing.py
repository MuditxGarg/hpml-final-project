"""Audit original-offer timing and summarize the matched L40S pacing study."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import math
from pathlib import Path
import re
import sys

from controller_report import phase_background, save_csv
from controller_study import read, sha, verify_bundle, write
from mixed_cache_probe import analyze
from report_cache_budget_sweep import accuracy_difference
from report_cap_ablation import json_rows


def quantile(values, q=.95):
    observed = sorted(v for v in values if v is not None)
    return observed[math.ceil(q*len(observed))-1] if observed else None


def clock_audit(raw, trace, rate, target_cost):
    """Reconstruct eligibility via virtual finish time and latency via stored timestamps."""
    if len(raw) != len(trace['events']):
        raise ValueError('Different number of offered and logged jobs')
    virtual_finish = trace['warmup_s']
    times = []
    for row, event in zip(raw, trace['events']):
        offer = event['at_s']
        if any(row.get(k) != v for k,v in event.items()):
            raise ValueError('Original offer, interval or payload changed')
        eligible = offer
        if rate and event['measured']:
            cost = target_cost if event['stream']=='target' else event['lengths']['1024'][0]
            virtual_finish = max(offer, virtual_finish) + cost/rate
            eligible = max(offer, virtual_finish-1.)
        if abs(row['planned_admission_s']-eligible) > 1e-7:
            raise ValueError('FIFO release disagrees with independent token-credit calculation')
        dispatch, finish = row.get('dispatched_at_s'), row.get('finished_at_s')
        latency = row.get('latency_s')
        if dispatch is not None:
            if dispatch < eligible-1e-6 or abs(row['dispatch_lag_s']-(dispatch-offer)) > 1e-7:
                raise ValueError('Dispatch preceded eligibility or the dispatched clock changed')
        if finish is not None:
            if dispatch is None or finish < dispatch or abs(latency-(finish-offer)) > 1e-7:
                raise ValueError('Client latency disagrees with original offer to completion')
        if row['status'] in ('completed','no_answer') and (dispatch is None or finish is None):
            raise ValueError('Transport completion lacks timestamps')
        if not event['measured']:
            continue
        stages = [s for part in row.get('parts',[]) for s in part.get('stages',[])]
        metrics = row.get('server_timing') or (stages[0].get('response',{}).get('metrics') if stages else {}) or {}
        queue_ms = metrics.get('queue_time_ms')
        queue_s = queue_ms/1000 if isinstance(queue_ms,(int,float)) and math.isfinite(queue_ms) and queue_ms>=0 else None
        if row['stream']=='background' and row['status']=='completed' and row['completion_tokens']!=row['lengths']['1024'][0]:
            raise ValueError('Synthetic background completion length changed')
        times.append(dict(event=row['id'], question=row.get('question_id'), stream=row['stream'], phase=row['phase'],
            status=row['status'], offered_at_s=offer, planned_admission_s=row['planned_admission_s'],
            dispatched_at_s=dispatch, finished_at_s=finish, planned_wait_s=eligible-offer,
            dispatch_wait_s=dispatch-offer if dispatch is not None else None,
            latency_s=latency, after_dispatch_s=finish-dispatch if finish is not None else None,
            engine_queue_s=queue_s, tokens=row.get('completion_tokens',0)))
    return times


def verify_server(directory, protocol, hardware, receipt):
    if ('L40S' not in hardware['gpu'] or hardware['dtype']!='bfloat16' or hardware['uuid']!=receipt['uuid']
            or hardware['slurm_job_id']!=receipt['job']):
        raise ValueError('Physical GPU or numerical precision differs from the matched block')
    command = read(directory/'command.json')
    expected = list(protocol['server_command'])
    expected[expected.index('--port')+1] = command[command.index('--port')+1]
    expected[expected.index('--kv-cache-memory-bytes')+1] = str(protocol['cache_bytes'])
    capacity = re.search(r'GPU KV cache size:\s*([\d,]+) tokens', (directory/'server.log').read_text())
    if command!=expected or not capacity or int(capacity[1].replace(',',''))!=protocol['cache_tokens']:
        raise ValueError('Model command or effective cache differs')


def block_locations(root, protocol):
    """Resolve execution shards against the original protocol and input hashes."""
    inputs = root/'inputs'
    master = read(inputs/'SHA256.json')
    master_seal = sha(inputs/'SHA256.json')
    if not (root/'lanes.json').exists():
        return {b['tag']:(root,master_seal) for b in protocol['blocks']}
    plan = read(root/'lanes.json')
    if plan['inputs_sha256'] != master_seal:
        raise ValueError('Execution plan references a different study')
    locations = {}
    for lane,entry in plan['lanes'].items():
        run = root/('lane-'+lane)
        local = run/'inputs'
        verify_bundle(local)
        seal = sha(local/'SHA256.json')
        subset = [b for b in protocol['blocks'] if b['tag'] in entry['blocks']]
        expected_manifest = dict(master, **{'protocol.json':sha(local/'protocol.json')})
        if (seal!=entry['manifest_sha256'] or read(local/'SHA256.json')!=expected_manifest
                or read(local/'protocol.json')!=dict(protocol,blocks=subset)
                or [b['tag'] for b in subset]!=entry['blocks']):
            raise ValueError('Execution shard differs from the registered scientific inputs')
        for b in subset:
            if b['tag'] in locations or b['seed'] not in entry['seeds']:
                raise ValueError('Matched block repeated or assigned to the wrong device group')
            locations[b['tag']] = (run,seal)
    if set(locations)!={b['tag'] for b in protocol['blocks']}:
        raise ValueError('Missing registered workload in execution plan')
    return locations


def collect(study, allow_partial=False):
    root = Path(study['root'])
    inp = root/'inputs'
    verify_bundle(inp)
    protocol, gold = read(inp/'protocol.json'), read(inp/'gold.json')
    limit = protocol['deadline_s']
    locations = block_locations(root,protocol)
    cells, grades, quarters, timings, manifests = [], [], [], [], {}
    for block in protocol['blocks']:
        run,seal = locations[block['tag']]
        base = run/'blocks'/block['tag']
        if allow_partial and not (base/'done.json').is_file():
            continue
        receipt = read(base/'done.json')
        if receipt['block']!=block or receipt['inputs_sha256']!=seal:
            raise ValueError('Block receipt differs from the frozen design')
        attempt = base/('job-'+receipt['job'])
        hardware_file = run/('job-'+receipt['job'])/'hardware.json'
        hw = read(hardware_file)
        trace = read(inp/'traces'/(block['tag']+'.json'))
        for position, arm in enumerate(block['order'], 1):
            meta = dict(seed=block['seed'],load=block['load'],share=block['share'],arm=arm)
            cell, server = attempt/arm, attempt/(arm+'-server')
            verify_server(server, protocol, hw, receipt)
            summary = analyze(cell, trace, gold, limit, output_budget=2048)
            raw = json_rows(cell/'jobs.jsonl')
            times = clock_audit(raw, trace, protocol['policies'][arm], protocol['target_cost'])
            grade_by_id = {g['question']:g for g in summary.pop('grades')}
            for row in times:
                row['useful'] = row['status']=='completed' and row['latency_s']<=limit
                if row['stream']=='target':
                    g = grade_by_id[row['question']]
                    row['useful'] = g['timely']
                    grades.append(dict(**meta, phase=row['phase'], **g))
            bg = [r for r in times if r['stream']=='background']
            target = [r for r in times if r['stream']=='target']
            if sum(r['useful'] for r in bg)!=summary['timely_background'] or sum(r['useful'] for r in target)!=summary['timely']:
                raise ValueError('Measured delivery counts differ')
            cell_quarters = []
            schedule = [entry for entry in trace['schedule'] if entry['phase']!='warmup']
            for i, (interval,original) in enumerate(zip(schedule,summary.pop('quarters'),strict=True), 1):
                phase = interval['phase']
                period = interval.get('period', 'pressure' if i%2 else 'recovery')
                subset = [r for r in bg if r['phase']==phase]
                downstream = phase_background([dict(r, latency_s=r['after_dispatch_s']) for r in subset], limit)
                if phase_background(subset,limit)!=original:
                    raise ValueError('Original-offer interval reconstruction differs')
                cell_quarters.append(dict(**meta, phase=phase, period=period, **original,
                    after_dispatch_p95_s=downstream['unconditional_p95_s'], after_dispatch_pass=downstream['meets_loose'],
                    extra_dispatch_only_pass=downstream['meets_loose'] and not original['meets_loose'],
                    dispatch_wait_p95_s=quantile(r['dispatch_wait_s'] for r in subset),
                    engine_queue_p95_s=quantile(r['engine_queue_s'] for r in subset)))
            quarters.extend(cell_quarters)
            timings.extend(dict(**meta, **r) for r in times)
            fails = {'drop','error','timeout','censored'}
            cells.append(dict(**meta, position=position, job=receipt['job'], uuid=hw['uuid'],
                **{k:v for k,v in summary.items() if k!='statuses'},
                no_answer=sum(r['status']=='no_answer' for r in target),
                transport_failures=sum(r['status'] in fails for r in times),
                dropped=sum(r['status']=='drop' for r in times),
                target_tokens=sum(r['tokens'] for r in target), bg_tokens=sum(r['tokens'] for r in bg),
                passed=sum(q['meets_loose'] for q in cell_quarters),
                maximum_p95_s=quantile((q['unconditional_p95_s'] for q in cell_quarters),1.)
                    if all(q['unconditional_p95_s'] is not None for q in cell_quarters) else None,
                after_dispatch_passed=sum(q['after_dispatch_pass'] for q in cell_quarters),
                extra_dispatch_only_passes=sum(q['extra_dispatch_only_pass'] for q in cell_quarters),
                max_dispatch_wait_s=quantile((r['dispatch_wait_s'] for r in times),1.)))
            sources = [cell/(f+'.jsonl') for f in ('jobs','server','gpu')]
            sources.extend([server/'command.json',server/'server.log',base/'done.json',hardware_file])
            manifests[block['tag']+'/'+arm] = {str(f.relative_to(root)):sha(f) for f in sources}
    expected = sum(len(block['order']) for block in protocol['blocks'])
    if not allow_partial and len(cells)!=expected:
        raise ValueError(f'Full study requires {expected} completed cells')
    return protocol, cells, grades, quarters, timings, manifests


def key(record):
    return record['load'],record['share'],record['arm']


def groups(rows):
    grouped = defaultdict(list)
    for r in rows:
        grouped[key(r)].append(r)
    return grouped


def summarize(protocol, cells, grades, quarters, timings):
    by_cell, by_grade, by_quarter, by_time = map(groups, (cells,grades,quarters,timings))
    conditions, comparisons = {}, []
    for k, batch in sorted(by_cell.items()):
        load, share, arm = k
        qs, ts = by_quarter[k], by_time[k]
        bg = [r for r in ts if r['stream']=='background']
        summed = {f:sum(c[f] for c in batch) for f in ('target_offers','correct','timely','background_offers',
            'timely_background','passed','after_dispatch_passed','extra_dispatch_only_passes','target_tokens','bg_tokens',
            'transport_failures','dropped','no_answer','wall_s','preemptions')}
        delivered = summed['timely']+summed['timely_background']
        goodput = delivered/summed['wall_s']
        p95s = [q['unconditional_p95_s'] for q in qs]
        pressure = [q for q in qs if q['period']=='pressure']
        recovery = [q for q in qs if q['period']=='recovery']
        conditions[k] = dict(load=load,share=share,arm=arm,panels=len(batch),quarters=len(qs), **summed,
            goodput=goodput, max_p95_s=max(p95s) if None not in p95s else None,
            pressure_passes=sum(q['meets_loose'] for q in pressure) if pressure else None,
            recovery_passes=sum(q['meets_loose'] for q in recovery) if recovery else None,
            actual_target_token_share=summed['target_tokens']/(summed['target_tokens']+summed['bg_tokens']),
            observed_pressure_bg_rps=sum(q['jobs'] for q in pressure)/(protocol.get('interval_s',50)*len(pressure)) if pressure else None,
            bg_latency_p95_s=phase_background(bg,protocol['deadline_s'])['unconditional_p95_s'],
            bg_dispatch_p50_s=quantile((r['dispatch_wait_s'] for r in bg),.5),
            bg_dispatch_p95_s=quantile(r['dispatch_wait_s'] for r in bg),
            bg_engine_queue_p95_s=quantile(r['engine_queue_s'] for r in bg),
            bg_engine_timing_count=sum(r['engine_queue_s'] is not None for r in bg),
            joules_per_useful=sum(c['joules'] for c in batch)/delivered if delivered and all(c['joules'] is not None for c in batch) else None)
    for k, c in conditions.items():
        load, share, arm = k
        if arm=='immediate':
            continue
        reference = (load, share, 'immediate')
        base = conditions[reference]
        accuracy = {f:accuracy_difference(by_grade[k],by_grade[reference],f,
            protocol['bootstrap_draws'],protocol['bootstrap_seed']) for f in ('timely','correct')}
        indexed = {r['seed']:r for r in by_cell[reference]}
        panel_effect = [r['whole_server_goodput']/indexed[r['seed']]['whole_server_goodput']-1 for r in by_cell[k]]
        left = {(r['seed'],r['event']):r for r in by_time[k] if r['stream']=='background'}
        right = {(r['seed'],r['event']):r for r in by_time[reference] if r['stream']=='background'}
        if left.keys()!=right.keys():
            raise ValueError('Paced and immediate offers differ')
        qualified = (c['passed']==c['quarters']==16 and c['goodput']>base['goodput']
                     and all(a['ci95'][0] >= -.05 for a in accuracy.values()))
        comparisons.append(dict(load=load,share=share,arm=arm,relative_goodput=c['goodput']/base['goodput']-1,
            panel_relative_goodput_range=[min(panel_effect),max(panel_effect)], positive_panels=sum(x>0 for x in panel_effect),
            timely_accuracy=accuracy['timely'], eventual_accuracy=accuracy['correct'], qualifies=qualified,
            rescued_background=sum(l['useful'] and not right[i]['useful'] for i,l in left.items()),
            regressed_background=sum(right[i]['useful'] and not l['useful'] for i,l in left.items())))
    return list(conditions.values()), comparisons


def report(study, output, partial=False):
    root = Path(study['root'])
    sys.path.insert(0,str(root/'inputs/source'))
    protocol,cells,grades,quarters,timings,sources = collect(study,partial)
    if not cells:
        raise ValueError('No completed matched blocks')
    conds, comparisons = summarize(protocol,cells,grades,quarters,timings)
    output.mkdir(parents=True,exist_ok=True)
    for name, records in [('cells',cells),('targets',grades),('quarters',quarters),('conditions',conds)]:
        save_csv(output/(name+'.csv'),records)
    with gzip.open(output/'request-timing.csv.gz','wt',newline='') as fp:
        writer = csv.DictWriter(fp, fieldnames=list(timings[0]))
        writer.writeheader()
        writer.writerows(timings)
    write(output/'raw-sources.json',dict(inputs=sha(root/'inputs/SHA256.json'),cells=sources))
    result = dict(complete=not partial, conditions=conds, comparisons=comparisons,
        measured_requests=len(timings), targets=len(grades), distinct_questions=len({g['question'] for g in grades}),
        background=len(timings)-len(grades), cells=len(cells), quarters=len(quarters),
        target_statuses=dict(Counter(r['status'] for r in timings if r['stream']=='target')),
        background_statuses=dict(Counter(r['status'] for r in timings if r['stream']=='background')))
    write(output/'result.json',result)
    print(f"Audited {len(cells)} cells, {len(timings)} measured requests and {len(quarters)} original-offer interval checks.",flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--partial',action='store_true')
    args=parser.parse_args()
    report(read(args.study),args.output,args.partial)
