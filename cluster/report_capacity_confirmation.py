"""Verify the frozen capacity-confirmation inputs and report the completed Slurm runs."""
import argparse
from collections import Counter
import csv
import gzip
from pathlib import Path

from capacity_confirmation import CONDITIONS, EXACT_TAG, FRESH_SEEDS, ORDERS
from capacity_diagnostics import iterations, progress, timing_window, validate_host
from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from report_admission_pacing import report
from report_cap_ablation import json_rows
from verify_admission_pacing import verify


def read_csv(path):
    opener = gzip.open if path.suffix=='.gz' else open
    with opener(path, 'rt', newline='') as stream:
        return list(csv.DictReader(stream))


def write_gzip(path, rows):
    if not rows:
        raise ValueError(f'Cannot write empty evidence table {path.name}')
    with gzip.open(path, 'wt', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def check_inputs(study):
    root, previous = Path(study['root']), Path(study['previous'])/'inputs'
    parent = read(previous/'protocol.json')
    exact, fresh = read(root/'exact.json'), read(root/'fresh.json')
    pairs = [[entry['name'] for entry in pair] for pair in exact['pairs']]
    if pairs != [['exact-1-plain','exact-1-timed'], ['exact-2-timed','exact-2-plain'], ['exact-3-plain','exact-3-timed']]:
        raise ValueError('Wrong diagnostic crossover order')
    if [e['name'] for e in fresh['lanes']] != [f'fresh-{i}' for i in range(1,5)]:
        raise ValueError('Incomplete fresh panel registry')
    archived = sha(previous/'traces'/(EXACT_TAG+'.json'))
    all_entries = [item for pair in exact['pairs'] for item in pair] + fresh['lanes']
    fresh_questions, seen = {}, set()
    measured = Counter()
    for entry in all_entries:
        name = entry['name']
        inputs = root/name/'inputs'
        verify_bundle(inputs)
        if sha(inputs/'SHA256.json')!=entry['input_sha256']:
            raise ValueError('Input manifest differs for '+name)
        protocol = read(inputs/'protocol.json')
        expected = list(parent['server_command'])
        if name.endswith('-timed'):
            expected.append('--enable-logging-iteration-details')
        if (protocol['server_command']!=expected or bool(protocol.get('sample_host_cpu'))!=name.endswith('-timed')
                or any(protocol[k]!=parent[k] for k in ('cache_bytes','cache_tokens','target_cap','target_cost','deadline_s','policies'))):
            raise ValueError('Serving or measurement settings differ for '+name)
        blocks = protocol['blocks']
        if name.startswith('exact-'):
            if [b['tag'] for b in blocks]!=[EXACT_TAG] or entry['trace_sha256']!={EXACT_TAG:archived}:
                raise ValueError('The original trace was not replayed')
            for file in ('questions.json','gold.json','calibration.json'):
                if sha(inputs/file)!=sha(previous/file):
                    raise ValueError('The exact replay has different prompts, answers or calibration')
        else:
            i=int(name.split('-')[1])-1
            if ([(b['load'],b['share']) for b in blocks]!=[CONDITIONS[j] for j in ORDERS[i]]
                    or {b['seed'] for b in blocks}!={FRESH_SEEDS[i]}):
                raise ValueError('Fresh panel differs from the registered design')
        ids = set()
        for b in blocks:
            path = inputs/'traces'/(b['tag']+'.json')
            trace = read(path)
            if sha(path)!=entry['trace_sha256'][b['tag']] or trace['seed']!=b['seed']:
                raise ValueError('Trace hash or decoding seed mismatch')
            offers = [r for r in trace['events'] if r['measured']]
            qids = [r['question_id'] for r in offers if r['stream']=='target']
            if len(set(qids))!=len(qids) or any(not 45<=r['at_s']<245 for r in offers):
                raise ValueError('Repeated target within a cell or wrong measurement clock')
            ids.update(qids)
            measured['exact' if name.startswith('exact-') else 'fresh'] += len(offers)
        if name.startswith('fresh-'):
            if ids & seen:
                raise ValueError('Fresh panels overlap')
            fresh_questions[name] = len(ids)
            seen.update(ids)
    prior = set(read(previous/'gold.json'))
    if prior & seen or len(seen)!=fresh['distinct_measured_targets']:
        raise ValueError('Fresh workload overlaps the original boundary study')
    checked = dict(status='verified', lanes=len(all_entries), pairs=pairs, exact_trace_sha256=archived,
                   fresh_panel_questions=fresh_questions, fresh_distinct_questions=len(seen),
                   measured_offers=dict(measured), input_hashes={r['name']:r['input_sha256'] for r in all_entries},
                   earlier_question_overlap=fresh['earlier_measured_id_overlap'])
    return checked, all_entries


def diagnostic_files(root, lane, protocol, block, raw_hashes, windows, native, host_rows):
    seed = block['seed']
    tag = block['tag']
    receipt = read(root/lane/'blocks'/tag/'done.json')
    attempt = root/lane/'blocks'/tag/('job-'+receipt['job'])
    directory = attempt/'immediate'
    server = json_rows(directory/'server.jsonl')
    gpu = json_rows(directory/'gpu.jsonl')
    trace=read(root/lane/'inputs/traces'/(tag+'.json'))
    start, end = trace['warmup_s'], trace['warmup_s']+trace['duration_s']
    record = dict(lane=lane, seed=seed, load=block['load'], share=block['share'], **progress(server,gpu,start,end))
    if not protocol.get('sample_host_cpu'):
        return record
    clock, samples = read(directory/'host-clock.json'), json_rows(directory/'host-cpu.jsonl')
    steps=iterations(attempt/'immediate-server/server.log',clock)
    validate_host(samples, steps, clock, start,end)
    for name in ('host-clock.json','host-cpu.jsonl'):
        path=directory/name
        raw_hashes[str(path.relative_to(root))]=sha(path)
    native.extend(dict(lane=lane, **r) for r in steps)
    for row in samples:
        for proc, counters in row['processes'].items():
            host_rows.append(dict(lane=lane, at_s=row['at_s'], wall_ns=row['wall_ns'], process=proc,
                                  pid=clock['pids'][proc], clock_ticks_per_s=clock['clock_ticks_per_s'], **counters))
    intervals=[('measurement',start,end)]+[(f'interval-{q+1}',start+50*q,start+50*(q+1)) for q in range(4)]
    if record['observed_recurrence']:
        intervals.append(('generation-pause',record['start_s'],record['end_s']))
    for label, left, right in intervals:
        windows.append(dict(lane=lane, window=label, **timing_window(samples,steps,clock,left,right)))
    return record


def aggregate(cells, quarters, historical, deadline):
    output = []
    for rate,share in CONDITIONS:
        group = [c for c in cells if c['lane'].startswith('fresh-') and c['load']==rate and int(c['share'])==share]
        intervals = [q for q in quarters if q['lane'].startswith('fresh-') and q['load']==rate and int(q['share'])==share]
        if len(group)!=4 or len(intervals)!=16 or len({(q['seed'],q['phase']) for q in intervals})!=16:
            raise ValueError(f'Incomplete panel or interval matrix for {rate}/{share}')
        passed = sum(q['meets_loose']=='True' for q in intervals)
        p95s = [float(q['unconditional_p95_s']) if q['unconditional_p95_s'] else None for q in intervals]
        worst = max(p95s) if None not in p95s else None
        prior, = [r for r in historical if r['load']==rate and int(r['share'])==share]
        counts = {k:sum(int(c[k]) for c in group) for k in ['target_offers','correct','timely','background_offers',
                                                               'timely_background','transport_failures','dropped']}
        elapsed = sum(float(c['wall_s']) for c in group)
        output.append(dict(load=rate, share=share, previous_passes=int(prior['passed']), fresh_passes=passed,
                           fresh_intervals=len(intervals), confirmed=passed==16 and int(prior['passed'])==int(prior['quarters'])==16,
                           worst_p95_s=worst, margin_s=deadline-worst if worst is not None else None,
                           timely_per_s=(counts['timely_background']+counts['timely'])/elapsed, **counts))
    return output


def plot(quarters, original, deadline, destination):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    def p95(row):
        return float(row['unconditional_p95_s']) if row['unconditional_p95_s'] else float('nan')

    fig, (ax, bx) = plt.subplots(1, 2, figsize=(10.5,4.4), constrained_layout=True)
    history = sorted((r for r in original if (r['seed'],r['load'],r['share'])==('20261701','r725','20')),
                     key=lambda r:r['phase'])
    xs = [1,2,3,4]
    ax.plot(xs,[p95(r) for r in history], color='#783d28', marker='o', linewidth=2.1, label='Original run', zorder=5)
    for mode, color, marker in [('plain','#245997','o'),('timed','#24816c','s')]:
        for repeat in range(1,4):
            rows=sorted((r for r in quarters if r['lane']==f'exact-{repeat}-{mode}'),key=lambda r:r['phase'])
            ax.plot(xs,[p95(r) for r in rows],color=color,marker=marker,linewidth=1,markersize=3,alpha=.8,
                    label={'plain':'Standard logging','timed':'Step timing'}[mode] if repeat==1 else None)
    ax.set(title='Exact replay at 7.25 requests/s, 20% target work', ylabel='Background p95 latency (s)',
           xticks=xs,xticklabels=['Pressure 1','Recovery 1','Pressure 2','Recovery 2'])
    ax.tick_params(axis='x',labelsize=8)
    for i,(rate,share) in enumerate(CONDITIONS):
        for r in quarters:
            if not r['lane'].startswith('fresh-') or (r['load'],int(r['share']))!=(rate,share):
                continue
            q=int(r['phase'][-1])
            panel=FRESH_SEEDS.index(int(r['seed']))
            delta=(panel-1.5)*.10+(q-2.5)*.018
            pressure=q in (1,3)
            bx.scatter(i+delta,p95(r),s=29,marker='o' if pressure else 's',
                       color='#28589a' if pressure else '#529179',alpha=.88)
    bx.set(title='Four fresh workload panels', xlabel='Reference peak (requests/s) and target work',
           xticks=[0,1,2],xticklabels=['7.00 · 10%','7.00 · 20%','7.25 · 10%'])
    bx.set_xlim(-.43,2.43)
    for axes in (ax,bx):
        axes.axhline(deadline,color='#5a5151',linestyle='--',linewidth=1,label='24.75 s deadline')
        axes.grid(axis='y',color='#e2e5e6',linewidth=.6)
        axes.spines[['top','right']].set_visible(False)
    ax.legend(fontsize=8,frameon=False)
    bx.legend(handles=[Line2D([],[],marker=m,linestyle='',color=c,label=t) for m,c,t in
                       [('o','#28589a','Pressure'),('s','#529179','Recovery')]],fontsize=8,frameon=False)
    fig.savefig(destination,dpi=160)
    plt.close(fig)


def finish(study, out):
    root = Path(study['root'])
    out.mkdir(parents=True,exist_ok=True)
    checks, registry = check_inputs(study)
    prior = Path(study['repo'])/'docs/results/2026-12-04-immediate-capacity'
    cells, quarters, timings, grades, signals, windows, native, hosts = [],[],[],[],[],[],[],[]
    raw_hashes, audits = {}, {}
    for entry in registry:
        lane = entry['name']
        local = root/lane
        spec = read(local/'study.json')
        audit = local/'audit'
        report(spec, audit)
        verify(spec, audit)
        audits[lane] = read(audit/'verification.json')
        for files in read(audit/'raw-sources.json')['cells'].values():
            raw_hashes.update({str(Path(lane)/p):digest for p,digest in files.items()})
        for name, target in [('cells.csv',cells),('quarters.csv',quarters),('request-timing.csv.gz',timings),('targets.csv',grades)]:
            target.extend(dict(lane=lane, **row) for row in read_csv(audit/name))
        protocol=read(local/'inputs/protocol.json')
        for block in protocol['blocks']:
            signals.append(diagnostic_files(root,lane,protocol,block,raw_hashes,windows,native,hosts))
    if len(cells)!=18 or len(quarters)!=72 or len(timings)!=sum(checks['measured_offers'].values()):
        raise ValueError('Verified outputs do not cover the frozen design')
    for pair in checks['pairs']:
        matched=[(r['job'],r['uuid']) for r in cells if r['lane'] in pair]
        if len(matched)!=2 or len(set(matched))!=1:
            raise ValueError('Exact control and timing runs did not share one GPU allocation')
    for lane in checks['fresh_panel_questions']:
        if len({(c['job'],c['uuid']) for c in cells if c['lane']==lane})!=1:
            raise ValueError('Fresh panel was split across devices')
    conditions = aggregate(cells,quarters,read_csv(prior/'conditions.csv'),protocol['deadline_s'])
    plot(quarters,read_csv(prior/'quarters.csv'),protocol['deadline_s'],out/'capacity.png')
    for filename, data in [('cells',cells),('quarters',quarters),('conditions',conditions),('generation-progress',signals),
                           ('engine-host-windows',windows)]:
        save_csv(out/(filename+'.csv'),data)
    for filename,data in [('request-timing',timings),('targets',grades),('engine-iterations',native),('host-cpu',hosts)]:
        write_gzip(out/(filename+'.csv.gz'),data)
    write(out/'protocol.json',dict(deadline_s=protocol['deadline_s'], input_verification=checks,
          design_sha256=sha(root/'common/design.md'), archived_study=str(root), prior_verification_sha256=sha(prior/'verification.json'),
          exact=read(root/'exact.json'), fresh=read(root/'fresh.json')))
    write(out/'raw-sources.json',raw_hashes)
    verification=dict(status='verified', lanes=audits, cells=len(cells), intervals=len(quarters), measured_offers=len(timings),
                      target_offers=len(grades), native_iterations=len(native), process_cpu_records=len(hosts),
                      raw_hashes=len(raw_hashes), conditions=conditions)
    write(out/'verification.json',verification)
    print(f"Verified {len(cells)} runs, {len(timings)} measured offers and {len(quarters)} interval p95s.", flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--inputs-only', action='store_true')
    args=parser.parse_args()
    study=read(args.study)
    if args.inputs_only:
        checks, _ = check_inputs(study)
        write(args.output,checks)
        print(f"Verified {checks['lanes']} workload directories and {sum(checks['measured_offers'].values())} planned offers.")
    else:
        finish(study,args.output)
