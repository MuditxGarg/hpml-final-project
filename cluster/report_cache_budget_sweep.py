"""Audit raw cache/budget replays and report matched effects by load."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
from statistics import mean
import sys

import numpy as np

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from pressure_workload import queue_evidence
from report_cap_ablation import json_rows


def audit(study):
    from mixed_cache_probe import analyze
    from profiling_pass import throttle_summary

    root = Path(study['root'])
    inputs = root/'inputs'
    verify_bundle(inputs)
    protocol = read(inputs/'protocol.json')
    provenance = read(inputs/'provenance.json')
    gold = read(inputs/'gold.json')
    if set(gold) != {q['id'] for q in read(inputs/'questions.json')}:
        raise ValueError('Gold key and target prompt identities differ')
    sealed = sha(inputs/'SHA256.json')
    cells, grades, quarters, sources = [], [], [], {}
    for entry in protocol['blocks']:
        seed, load = entry['seed'], entry['load']
        tag = f'{seed}-{load}'
        block = root/'blocks'/tag
        if not (block/'done.json').exists():
            continue
        stamp = read(block/'done.json')
        trace_file = inputs/'traces'/(tag+'.json')
        if (stamp['inputs_sha256'] != sealed or stamp['trace_sha256'] != sha(trace_file)
                or stamp['order'] != entry['order']):
            raise ValueError(f'Seal or assignment mismatch in {tag}')
        trace = read(trace_file)
        job = stamp['job']
        hw = read(root/('job-'+job)/'hardware.json')
        if hw['uuid'] != stamp['uuid'] or 'L40S' not in hw['gpu'] or hw['dtype']!='bfloat16':
            raise ValueError(f'Inconsistent hardware in {tag}')
        expected_ids = set(provenance['questions_by_seed'][str(seed)])
        phase_defs = [s for s in trace['schedule'] if s['phase']!='warmup']
        for slot,(factor,budget) in enumerate(entry['order'],1):
            ident = dict(seed=seed, load=load, cache=factor, budget=budget)
            cell_name = f'x{factor}-{budget}'
            directory = block/('job-'+job)/cell_name
            server = directory.with_name(cell_name+'-server')
            cmd = read(server/'command.json')
            expected = list(protocol['server_command'])
            expected[expected.index('--port')+1] = cmd[cmd.index('--port')+1]
            expected[expected.index('--kv-cache-memory-bytes')+1] = str(6383992832*factor)
            count = re.search(r'GPU KV cache size:\s*([\d,]+) tokens', (server/'server.log').read_text())
            if expected != cmd or not count or int(count[1].replace(',','')) != 55664*factor:
                raise ValueError(f'Effective server settings mismatch in {tag}/{cell_name}')
            cell = analyze(directory,trace,gold,protocol['deadline_s'],budget)
            observed = cell.pop('grades')
            if cell['target_offers']!=48 or {g['question'] for g in observed} != expected_ids:
                raise ValueError(f'Incomplete target set for {tag}/{cell_name}')
            bg_quarters = cell.pop('quarters')
            metric_rows = json_rows(directory/'server.jsonl')
            samples = json_rows(directory/'gpu.jsonl')
            phase_queue = queue_evidence(metric_rows, trace['schedule'])
            bg_counts = protocol['loads'][load]
            if any(q['jobs']!=bg_counts[i%2] for i,q in enumerate(bg_quarters)) or len(bg_quarters)!=4:
                raise ValueError(f'Background offer counts differ in {tag}/{cell_name}')
            for i,(phase,q,gauge) in enumerate(zip(phase_defs,bg_quarters,phase_queue)):
                quarters.append(dict(**ident, phase=phase['phase'], pressure=i%2==0, **q,
                                     queue_coverage=gauge['coverage'], mean_waiting=gauge['mean_waiting'],
                                     max_waiting=gauge['max_waiting'], waiting_fraction=gauge['waiting_fraction']))
            for g in observed:
                grades.append(dict(**ident,**g))
            gpu = [r['gpu'] for r in samples if r.get('gpu') and trace['warmup_s']<=r['at_s']<trace['warmup_s']+trace['duration_s']]
            values = [r['memory.used'] for r in gpu if r.get('memory.used') is not None]
            throttles = throttle_summary(gpu)
            rows = json_rows(directory/'jobs.jsonl')
            bg_status = Counter(r['status'] for r in rows if r['measured'] and r['stream']=='background')
            for row in rows:
                if row['measured'] and row['stream']=='background' and row['status']=='completed':
                    if row['completion_tokens']!=row['lengths']['1024'][0]:
                        raise ValueError('Background completion length mismatch')
            target_tokens = sum(g['tokens'] or 0 for g in observed)
            p95s = [q['unconditional_p95_s'] for q in bg_quarters]
            cells.append(dict(**ident, position=slot, job=job, uuid=hw['uuid'], **cell,
                              target_tokens=target_tokens, background_statuses=dict(bg_status),
                              passed_quarters=sum(q['meets_loose'] for q in bg_quarters),
                              max_quarter_p95_s=max(p95s) if None not in p95s else None,
                              mean_memory_mib=mean(values) if values else None, peak_memory_mib=max(values,default=None),
                              power_limits_w=sorted({r['power.limit'] for r in gpu if r.get('power.limit') is not None}),
                              throttle=throttles, queue_verified=all(q['coverage'] for q in phase_queue)))
            sources[tag+'/'+cell_name] = {str(f.relative_to(root)):sha(f) for f in (
                directory/'jobs.jsonl',directory/'server.jsonl',directory/'gpu.jsonl',server/'command.json',
                server/'server.log',block/'done.json')}
    return protocol, cells, grades, quarters, sources


def pooled(rows):
    if not rows: return {}
    delivered = sum(c['timely']+c['timely_background'] for c in rows)
    energy = [c['joules'] for c in rows]
    memory = [c['mean_memory_mib'] for c in rows]
    p95s = [c['max_quarter_p95_s'] for c in rows]
    def total(field):
        return sum(c[field] for c in rows)
    return dict(panels=len(rows), targets=total('target_offers'), timely=total('timely'), eventual=total('correct'),
                timely_background=total('timely_background'), background=total('background_offers'),
                target_tokens=total('target_tokens'), pass_quarters=total('passed_quarters'), quarters=4*len(rows),
                max_quarter_p95_s=max(p95s) if None not in p95s else None,
                goodput=delivered/total('wall_s'), preemptions=round(total('preemptions')),
                energy_per_timely=sum(energy)/delivered if None not in energy and delivered else None,
                mean_memory_mib=mean(memory) if None not in memory else None,
                peak_memory_mib=max(c['peak_memory_mib'] for c in rows) if None not in memory else None,
                background_failures=sum(c['background_offers']-c['background_statuses'].get('completed',0) for c in rows),
                target_statuses=dict(sum((Counter(c['statuses']) for c in rows),Counter())),
                feasible=len(rows)==4 and total('passed_quarters')==16)


def accuracy_difference(left, right, field, draws, seed):
    """Paired question bootstrap, stratified by each of the measured serving panels."""
    a={(g['seed'],g['question']):g[field] for g in left}
    b={(g['seed'],g['question']):g[field] for g in right}
    if a.keys()!=b.keys() or len(a)!=len(left) or len(b)!=len(right):
        raise ValueError('Paired target identities differ')
    rng=np.random.default_rng(seed)
    resampled=np.zeros(draws)
    differences=[]
    for block in sorted({k[0] for k in a}):
        delta=np.array([int(a[k])-int(b[k]) for k in sorted(a) if k[0]==block])
        differences.extend(delta)
        resampled+=delta[rng.integers(0,len(delta),size=(draws,len(delta)))].sum(axis=1)
    return dict(value=float(np.mean(differences)),ci95=np.quantile(resampled/len(differences),[.025,.975]).tolist())


def summarize(protocol, cells, grades):
    grouped, outcomes = defaultdict(list), defaultdict(list)
    def key(row):return row['load'],row['cache'],row['budget']
    for c in cells:grouped[key(c)].append(c)
    for g in grades:outcomes[key(g)].append(g)
    totals={k:pooled(v) for k,v in grouped.items()}
    contrasts=[]
    interactions={}
    all_loads=list(protocol['loads'])
    for load in all_loads:
        pairs=[('cache', (load,2,b), (load,1,b)) for b in (1536,2048)]
        pairs += [('budget',(load,f,1536),(load,f,2048)) for f in (1,2)]
        for kind,left,right in pairs:
            if left not in totals or right not in totals:continue
            a,b=totals[left],totals[right]
            left_rows={c['seed']:c for c in grouped[left]}
            right_rows={c['seed']:c for c in grouped[right]}
            if left_rows.keys()!=right_rows.keys():raise ValueError('Matched panels differ')
            by_seed={}
            for seed in sorted(left_rows):
                x,y=left_rows[seed],right_rows[seed]
                by_seed[str(seed)]=dict(relative_goodput=x['whole_server_goodput']/y['whole_server_goodput']-1,
                       timely_difference=x['timely']-y['timely'],eventual_difference=x['correct']-y['correct'],
                       on_time_background_difference=x['timely_background']-y['timely_background'],
                       preemption_difference=x['preemptions']-y['preemptions'])
            accuracy={name:accuracy_difference(outcomes[left],outcomes[right],field,protocol['bootstrap_draws'],protocol['bootstrap_seed'])
                      for name,field in [('timely_accuracy','timely'),('eventual_accuracy','correct')]}
            gain=a['goodput']/b['goodput']-1
            per_trace=[v['relative_goodput'] for v in by_seed.values()]
            contrasts.append(dict(load=load,comparison=kind,cache=left[1] if kind=='budget' else None,
                    budget=left[2] if kind=='cache' else None,relative_goodput=gain,
                    panel_goodput_range=[min(per_trace),max(per_trace)],**accuracy,
                    relative_target_tokens=a['target_tokens']/b['target_tokens']-1,
                    background_fraction_gap=a['timely_background']/a['background']-b['timely_background']/b['background'],
                    memory_delta_mib=a['mean_memory_mib']-b['mean_memory_mib'] if None not in (a['mean_memory_mib'],b['mean_memory_mib']) else None,
                    short_budget_qualified=(a['feasible'] and gain>0 and all(v['ci95'][0]>=-.05 for v in accuracy.values())) if kind=='budget' else None,
                    by_seed=by_seed))
        cache=[c for c in contrasts if c['load']==load and c['comparison']=='cache']
        if len(cache)==2:
            ratios={c['budget']:1+c['relative_goodput'] for c in cache}
            interactions[load]=ratios[1536]/ratios[2048]-1
    operating=[]
    for factor,budget in [(1,2048),(2,2048),(1,1536),(2,1536)]:
        feasible=[load for load in all_loads if totals.get((load,factor,budget),{}).get('feasible')]
        operating.append(dict(cache=factor,budget=budget,feasible_loads=feasible,
                              highest_pressure_rps=protocol['loads'][feasible[-1]][0]/50 if feasible else None))
    return dict(planned_cells=len(protocol['blocks'])*4, completed_cells=len(cells),
                matched_blocks=len(cells)//4, unique_questions=len({g['question'] for g in grades}),
                target_offers=len(grades), background_offers=sum(c['background_offers'] for c in cells),
                quarter_checks=len(cells)*4, deadline_s=protocol['deadline_s'],operating_points=operating,
                conditions=[dict(load=k[0],cache=k[1],budget=k[2],**v) for k,v in totals.items()],
                contrasts=contrasts, cache_gain_ratio_short_over_standard_minus_one=interactions)


def report(study, output, require_complete=False):
    from datetime import datetime,timezone
    inputs=Path(study['root'])/'inputs'
    sys.path.insert(0,str(inputs/'source'))
    protocol,cells,grades,quarters,sources=audit(study)
    result=summarize(protocol,cells,grades)
    if require_complete and result['completed_cells']!=result['planned_cells']:
        raise ValueError(f"Only {result['completed_cells']} of {result['planned_cells']} matched cells finished")
    output.mkdir(parents=True,exist_ok=True)
    write(output/'result.json',result)
    if cells:
        save_csv(output/'cells.csv',cells)
        save_csv(output/'targets.csv',grades)
        save_csv(output/'quarters.csv',quarters)
        save_csv(output/'conditions.csv',result['conditions'])
    write(output/'measured-sources.json',dict(inputs_sha256=sha(inputs/'SHA256.json'),measurement_sources=sources,
          auditor_sha256=sha(Path(__file__)),audited_utc=datetime.now(timezone.utc).isoformat()))
    print(f"Audited {result['matched_blocks']} matched blocks, {len(grades)} target offers and {len(quarters)} quarters.")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--require-complete',action='store_true')
    args=parser.parse_args()
    study=read(args.study)
    report(study,args.output or Path(study['curated_output']),args.require_complete)
