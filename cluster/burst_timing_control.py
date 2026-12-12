"""Prepare and audit matched recorded and evenly spaced arrivals at 7.00 requests/s."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from publish_capacity_confirmation import accounting
from report_admission_pacing import report
from report_capacity_confirmation import diagnostic_files, read_csv, write_gzip
from verify_admission_pacing import verify


def even_trace(trace):
    groups = {s['phase']:[] for s in trace['schedule'] if s['phase']!='warmup'}
    events = [e for e in trace['events'] if not e['measured']]
    for event in trace['events']:
        if event['measured']:
            groups[event['phase']].append(event)
    for s in trace['schedule'][1:]:
        batch = groups[s['phase']]
        length = s['end_s']-s['start_s']
        for j,event in enumerate(batch):
            events.append(dict(event,at_s=s['start_s']+(j+.5)*length/len(batch)))
    return dict(trace,events=events,timing_control='Evenly spaced, preserving order and each recorded interval count')


def prepare(study):
    root, parent, dest = (Path(study[k]) for k in ('root','parent','curated_output'))
    previous = read(parent/'protocol.json')
    specs = []
    shutil.copyfile(dest/'design.md',root/'design.md')
    shutil.copyfile(Path(__file__),root/'preparation.py')
    for i,entry in enumerate(previous['pairs'][:2]):
        name, seed = entry['lane'], entry['seed']
        old = parent/name/'inputs'
        verify_bundle(old)
        if sha(old/'SHA256.json')!=entry['input_sha256']:
            raise ValueError('Registered parent inputs changed')
        lane = root/name
        inp = lane/'inputs'
        (inp/'traces').mkdir(parents=True)
        for group in ('cluster','source'):
            shutil.copytree(old/group,inp/group,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        for f in ('calibration.json','questions.json','gold.json'):
            shutil.copyfile(old/f,inp/f)
        shutil.copyfile(root/'design.md',inp/'design.md')
        protocol = read(old/'protocol.json')
        b, = [b for b in protocol['blocks'] if b['load']=='r700']
        source = old/'traces'/(b['tag']+'.json')
        order = ['recorded','even'] if i==0 else ['even','recorded']
        blocks = [dict(b,load=mode,tag=f'{seed}-r700-{mode}') for mode in order]
        hashes = {}
        for block in blocks:
            target = inp/'traces'/(block['tag']+'.json')
            if block['load']=='recorded':
                shutil.copyfile(source,target)
            else:
                write(target,even_trace(read(source)))
            hashes[block['load']] = sha(target)
        protocol.update(blocks=blocks,loads={mode:dict(reference_peak_rps=7.,reference_mean_rps=4.71) for mode in order})
        write(inp/'protocol.json',protocol)
        write(inp/'SHA256.json',{str(f.relative_to(inp)):sha(f) for f in sorted(inp.rglob('*')) if f.is_file()})
        verify_bundle(inp)
        write(lane/'study.json',dict(root=str(lane),assets=study['assets']))
        specs.append(dict(lane=name,seed=seed,order=order,trace_sha256=hashes,parent_input_sha256=entry['input_sha256'],
                          parent_recorded_sha256=sha(source),input_sha256=sha(inp/'SHA256.json')))
    write(root/'protocol.json',dict(registered_utc=datetime.now(timezone.utc).isoformat(),parent_protocol_sha256=sha(parent/'protocol.json'),
          design_sha256=sha(root/'design.md'),preparation_sha256=sha(root/'preparation.py'),pairs=specs,
          deadline_s=previous['deadline_s'],measurement_s=600,interval_s=50,prior_observed=['pair-1/r700']))
    print('Froze two recorded/even pairs.',flush=True)


def verify_pair(root, parent, entry):
    inp = root/entry['lane']/'inputs'
    old = parent/entry['lane']/'inputs'
    verify_bundle(inp)
    protocol = read(inp/'protocol.json')
    previous = read(old/'protocol.json')
    parent_block, = [b for b in previous['blocks'] if b['load']=='r700']
    parent_path = old/'traces'/(parent_block['tag']+'.json')
    paths = {b['load']:inp/'traces'/(b['tag']+'.json') for b in protocol['blocks']}
    if (list(paths)!=entry['order'] or sha(inp/'SHA256.json')!=entry['input_sha256'] or sha(old/'SHA256.json')!=entry['parent_input_sha256']
            or sha(parent_path)!=sha(paths['recorded']) or sha(paths['recorded'])!=entry['parent_recorded_sha256']
            or any(sha(path)!=entry['trace_sha256'][mode] for mode,path in paths.items())
            or any(sha(inp/k)!=sha(old/k) for k in ('questions.json','gold.json','calibration.json'))
            or any(protocol[k]!=previous[k] for k in ('server_command','policies','deadline_s','target_cap','cache_tokens','cache_bytes'))):
        raise ValueError('Source, matched serving settings or order changed')
    a,b = read(paths['recorded']),read(paths['even'])
    if len(a['events'])!=len(b['events']) or a['seed']!=b['seed'] or a['prompts']!=b['prompts'] or a['schedule']!=b['schedule']:
        raise ValueError('Timing control altered source payloads or clock')
    for orig,even in zip(a['events'],b['events']):
        if dict(orig,at_s=even['at_s'])!=even or not orig['measured'] and orig!=even:
            raise ValueError('Timing control changed an offer beyond its measurement timestamp')
    for s in b['schedule'][1:]:
        group = [e for e in b['events'] if e['phase']==s['phase']]
        for j,e in enumerate(group):
            expected = s['start_s']+(2*j+1)*(s['end_s']-s['start_s'])/(2*len(group))
            if abs(e['at_s']-expected)>1e-9:
                raise ValueError('Even source clock mismatch')
    return protocol


def finish(study):
    root, parent, dest = (Path(study[k]) for k in ('root','parent','curated_output'))
    registry = read(root/'protocol.json')
    if (registry['design_sha256']!=sha(dest/'design.md') or registry['preparation_sha256']!=sha(root/'preparation.py')
            or registry['parent_protocol_sha256']!=sha(parent/'protocol.json')):
        raise ValueError('Changed timing-control protocol')
    out = root/'verified-results'
    out.mkdir(exist_ok=True)
    qs, cells, targets, requests, signals, audits, hashes = [],[],[],[],[],{},{}
    for entry in registry['pairs']:
        lane = entry['lane']
        p = verify_pair(root,parent,entry)
        local = root/lane
        spec,audit = read(local/'study.json'),local/'audit'
        report(spec,audit)
        verify(spec,audit)
        audits[lane] = read(audit/'verification.json')
        pair_cells = read_csv(audit/'cells.csv')
        if len(pair_cells)!=2 or len({(r['job'],r['uuid']) for r in pair_cells})!=1:
            raise ValueError('The timing comparison requires one physical device per pair')
        for f,combined in [('quarters.csv',qs),('cells.csv',cells),('targets.csv',targets),('request-timing.csv.gz',requests)]:
            combined.extend(dict(lane=lane,**r) for r in read_csv(audit/f))
        for files in read(audit/'raw-sources.json')['cells'].values():
            hashes.update({str(Path(lane)/k):v for k,v in files.items()})
        for b in p['blocks']:
            signals.append(diagnostic_files(root,lane,p,b,hashes,[],[],[]))
    if len(cells)!=4 or len(qs)!=48 or len(requests)!=sum(a['original_offers_checked'] for a in audits.values()):
        raise ValueError('Incomplete timing-control comparison')
    details, decisions = [], []
    for entry in registry['pairs']:
        lane = entry['lane']
        observations = {(q['load'],q['phase']):q for q in qs if q['lane']==lane}
        cleared, introduced = 0,0
        for i in range(1,13):
            phase = f'interval-{i}'
            a,b = [observations[k,phase] for k in ('recorded','even')]
            passed_a,passed_b = a['meets_loose']=='True',b['meets_loose']=='True'
            cleared += passed_b and not passed_a
            introduced += passed_a and not passed_b
            details.append(dict(lane=lane,phase=phase,background=a['jobs'],recorded_p95_s=a['unconditional_p95_s'],
                           even_p95_s=b['unconditional_p95_s'],recorded_queue_p95_s=a['engine_queue_p95_s'],
                           even_queue_p95_s=b['engine_queue_p95_s'],recorded_pass=passed_a,even_pass=passed_b))
            if a['jobs']!=b['jobs']:
                raise ValueError('Different interval composition between timing arms')
        ca,cb = [next(c for c in cells if (c['lane'],c['load'])==(lane,k)) for k in ('recorded','even')]
        va,vb = (float(c['maximum_p95_s'] or 'inf') for c in (ca,cb))
        decisions.append(dict(lane=lane,cleared=cleared,introduced=introduced,worst_recorded_s=va,
                         worst_even_s=vb,timing_contribution=cleared>0 and introduced==0 and vb<va))
    for name,rows in [('paired-intervals',details),('intervals',qs),('cells',cells),('generation-progress',signals),('decisions',decisions)]:
        save_csv(out/(name+'.csv'),rows)
    write_gzip(out/'request-timing.csv.gz',requests)
    write_gzip(out/'targets.csv.gz',targets)
    usage = accounting({c['job'] for c in cells})
    write(out/'accounting.json',usage)
    write(out/'verification.json',dict(status='verified',runs=len(cells),intervals=len(qs),measured_offers=len(requests),
          target_offers=len(targets),archive=root.name,lanes=audits,raw_files_sha256=hashes))
    shutil.copyfile(root/'protocol.json',out/'protocol.json')
    lines = ['# Does within-interval burst timing account for the misses?','',
             'Two pairs replayed the 7.00 reference workload at 10% target work. Both arms served the same offers in the same order. Only their timing within each 50-second interval changed. The second excerpt was selected before observing its serving results. [Registered control](design.md) · [Original burst comparison](../README.md)','',
             '| Excerpt | Arrivals | Passing intervals | Worst p95 (s) | Timely background | Timely correct targets |',
             '|---|---|---:|---:|---:|---:|']
    for lane in ('pair-1','pair-2'):
        for mode in ('recorded','even'):
            c, = [r for r in cells if (r['lane'],r['load'])==(lane,mode)]
            worst = float(c['maximum_p95_s'] or 'inf')
            lines.append(f"| {lane[-1]} | {mode.capitalize()} | {c['passed']}/12 | {worst:.2f} | {c['timely_background']}/{c['background_offers']} | {c['timely']}/{c['target_offers']} |")
    lines.append('')
    for d in decisions:
        lines.append(f"On excerpt {d['lane'][-1]}, regular spacing cleared {d['cleared']} interval misses and introduced {d['introduced']}. "
                     f"The registered timing-contribution rule {'was met' if d['timing_contribution'] else 'was not met'}.")
    lines.extend(['','Regular spacing changes when requests arrive from upstream. An admission controller would still be accountable for delay from the original offer. '
                  '[Latency and engine queue time for each paired interval](paired-intervals.csv) · [Decision checks](decisions.csv) · [Raw timings](request-timing.csv.gz) · [Target grades](targets.csv.gz)','',
                  f"The audit checked {len(requests):,} offers across four fresh L40S server starts. The ten-second active-generation pause criterion was met in {sum(s['observed_recurrence'] for s in signals)}/4 runs. "
                  '[Audit](verification.json) · [Telemetry](generation-progress.csv) · [Code](../../../../cluster/burst_timing_control.py)'])
    if usage['complete']:
        lines.extend(['',f"Slurm recorded {usage['gpu_hours']:.2f} L40S GPU-hours. [Job accounting](accounting.json)"])
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    for source in sorted(out.iterdir(),key=lambda path:path.name=='README.md'):
        stage = dest/(source.name+'.part')
        shutil.copyfile(source,stage)
        stage.replace(dest/source.name)
    print(f'Verified {len(requests)} timing-control offers.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=('prepare','finish'))
    parser.add_argument('study',type=Path)
    args=parser.parse_args()
    (prepare if args.stage=='prepare' else finish)(read(args.study))
