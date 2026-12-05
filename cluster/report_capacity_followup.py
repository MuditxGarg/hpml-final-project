"""Audit the capacity, Azure burst and controllable-share experiments against frozen offers."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import math
from pathlib import Path
import re
from statistics import mean, median
import sys

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from mixed_cache_probe import analyze
from pressure_workload import queue_evidence
from report_cap_ablation import json_rows
from report_cache_budget_sweep import accuracy_difference, pooled

TIMING_FIELDS=('queue_time_ms','time_to_first_token_ms','generation_time_ms')


def collect_specs(study, stage):
    root=Path(study['root']);inp=root/'inputs';p=read(inp/'protocol.json')
    if stage=='boundary':
        for entry in p['blocks']:
            seed,rate=entry['seed'],entry['load'];tag=f'{seed}-{rate}'
            base=root/'blocks'/tag
            if not (base/'done.json').is_file():continue
            stamp=read(base/'done.json');trace=inp/'traces'/(tag+'.json')
            if (stamp['order']!=entry['order'] or stamp['inputs_sha256']!=sha(inp/'SHA256.json')
                    or stamp['trace_sha256']!=sha(trace)):
                raise ValueError(f'Invalid boundary receipt for {tag}')
            for i,(factor,budget) in enumerate(entry['order'],1):
                yield dict(stage=stage,seed=seed,rate=rate,cache=factor,policy=str(budget),shape='square',share=0,
                      position=i,trace=trace,base=base,job=stamp['job'],uuid=stamp['uuid'],name=f'x{factor}-{budget}',session=root)
        return
    ext=root/'extension';stage_root=root/stage
    if not (stage_root/'selection.json').is_file():return
    rate=read(stage_root/'selection.json')['rate']
    for entry in read(ext/'catalog.json')[rate][stage]:
        base=stage_root/'blocks'/entry['tag']
        if not (base/'done.json').is_file():continue
        stamp=read(base/'done.json')
        if (stamp['entry']!=entry or stamp['rate']!=rate or stamp['inputs_sha256']!=sha(inp/'SHA256.json')
                or stamp['extension_sha256']!=sha(ext/'SHA256.json')):
            raise ValueError(f'Invalid {stage} block receipt')
        for i,c in enumerate(entry['cells'],1):
            yield dict(stage=stage,seed=entry['seed'],rate=rate,cache=c['cache'],policy=c['policy'],
                 shape=c.get('shape','square'),share=entry.get('share',0),position=i,trace=ext/'options'/rate/c['trace'],
                 base=base,job=stamp['job'],uuid=stamp['uuid'],name=c['name'],session=stage_root)


def request_timing(row, limit):
    transport=row['status'] in ('completed','no_answer')
    metrics=row.get('server_timing') or {}
    if row['stream']=='target' and transport:
        stages=[s for part in row.get('parts',[]) for s in part.get('stages',[])]
        if len(stages)!=1:raise ValueError('Expected one direct-generation timing stream')
        metrics=stages[0].get('response',{}).get('metrics') or {}
    # vLLM timestamps can reset after preemption. Retain valid fields separately.
    values={name:(float(metrics[name])/1000 if isinstance(metrics.get(name),(int,float))
                 and math.isfinite(metrics[name]) and metrics[name]>=0 else None) for name in TIMING_FIELDS}
    latency=row.get('latency_s') if transport else None
    return dict(event=row['id'],stream=row['stream'],phase=row['phase'],status=row['status'],
                delivery=('timely' if latency<=limit else 'late') if latency is not None else 'failed',
                latency_s=latency,queue_s=values['queue_time_ms'],scheduled_to_first_s=values['time_to_first_token_ms'],
                generation_s=values['generation_time_ms'],completion_tokens=row.get('completion_tokens'))


def check_routing(trace, targets, policy_name):
    from capacity_extensions import policy_for
    from matched_real_answers import recorded_action
    if policy_name=='2048':
        return dict(capped=0,capped_with_wait=0,waiting_decisions=0,overrides=0,stale=0)
    ids=[e['question_id'] for e in trace['events'] if e['measured'] and e['stream']=='target']
    bound=policy_for(policy_name,trace).for_cell(ids,trace['seed'])
    ordered=sorted(targets,key=lambda r:r.get('policy_decision_index',-1))
    if len(ordered)!=len(ids) or [r.get('policy_decision_index') for r in ordered]!=list(range(len(ids))):
        raise ValueError('Live quota decisions are missing or duplicated')
    capped=waitcap=waiting=overrides=stale=0
    for row in ordered:
        signal=row['policy_signal'];action,reason=bound.choose(signal,trace['seed'],row['question_id'])
        limited=len(action)==4
        if (row.get('policy')!=policy_name or row.get('policy_reason')!=reason
                or recorded_action(row)!=('1:0+cap@1536' if limited else '1:0')):
            raise ValueError('Raw assignment differs from the replayed policy')
        with_wait=bool(signal and signal['waiting']>0)
        capped+=int(limited);waiting+=int(with_wait);waitcap+=int(with_wait and limited)
        overrides+=int(reason.startswith('quota override'));stale+=int(signal is None or signal['age_s']>5)
    if capped*3!=len(targets):raise ValueError('One-third cap quota missed')
    return dict(capped=capped,capped_with_wait=waitcap,waiting_decisions=waiting,overrides=overrides,stale=stale)


def collect(study, stages):
    from matched_real_answers import recorded_action
    root=Path(study['root']);inp=root/'inputs';p=read(inp/'protocol.json')
    verify_bundle(inp);verify_bundle(root/'extension')
    gold=read(inp/'gold.json');limit=p['deadline_s'];cells=[];grades=[];quarters=[];timings=[];sources={}
    for stage in stages:
        for c in collect_specs(study,stage):
            tag={k:c[k] for k in ('stage','seed','rate','cache','policy','shape','share')}
            base=c['base'];attempt=base/('job-'+c['job']);cell=attempt/c['name'];server=attempt/(c['name']+'-server')
            trace=read(c['trace']);hw=read(c['session']/('job-'+c['job'])/'hardware.json')
            if hw['uuid']!=c['uuid'] or 'L40S' not in hw['gpu'] or hw['dtype']!='bfloat16':
                raise ValueError('Matched GPU identity differs')
            command=read(server/'command.json');expected=list(p['server_command'])
            expected[expected.index('--port')+1]=command[command.index('--port')+1]
            expected[expected.index('--kv-cache-memory-bytes')+1]=str(6383992832*c['cache'])
            actual=re.search(r'GPU KV cache size:\s*([\d,]+) tokens',(server/'server.log').read_text())
            if command!=expected or not actual or int(actual[1].replace(',',''))!=55664*c['cache']:
                raise ValueError('Effective cache or serving settings differ')
            m=analyze(cell,trace,gold,limit,2048 if c['policy']=='2048' else None)
            raw=json_rows(cell/'jobs.jsonl');targets=[r for r in raw if r['measured'] and r['stream']=='target']
            bg=[r for r in raw if r['measured'] and r['stream']=='background']
            if {r['question_id'] for r in targets}!={e['question_id'] for e in trace['events'] if e['stream']=='target'}:
                raise ValueError('Target identities differ')
            actions=check_routing(trace,targets,c['policy'])
            by_id={r['question_id']:r for r in targets}
            for g in m.pop('grades'):
                r=by_id[g['question']]
                grades.append(dict(**tag,**g,action=recorded_action(r),phase=r['phase'],
                       decision_index=r.get('policy_decision_index'),reason=r.get('policy_reason')))
            if any(r['completion_tokens']!=r['lengths']['1024'][0] for r in bg if r['status']=='completed'):
                raise ValueError('Synthetic background length mismatch')
            timings.extend(dict(**tag,**request_timing(r,limit)) for r in raw if r['measured'])
            phase_rows=m.pop('quarters')
            gauge=queue_evidence(json_rows(cell/'server.jsonl'),trace['schedule'])
            for i,(q,g) in enumerate(zip(phase_rows,gauge)):
                expected_bg=sum(e['phase']==f'interval-{i+1}' and e['stream']=='background' for e in trace['events'])
                if q['jobs']!=expected_bg:raise ValueError('Wrong phase denominator')
                quarters.append(dict(**tag,phase=f'interval-{i+1}',**q,mean_waiting=g['mean_waiting'],
                                     waiting_fraction=g['waiting_fraction'],queue_coverage=g['coverage']))
            device=[r['gpu'] for r in json_rows(cell/'gpu.jsonl') if r.get('gpu')
                    and trace['warmup_s']<=r['at_s']<trace['warmup_s']+trace['duration_s']]
            mem=[v['memory.used'] for v in device if v.get('memory.used') is not None]
            tails=[q['unconditional_p95_s'] for q in phase_rows]
            target_tokens=sum(r.get('completion_tokens') or 0 for r in targets)
            bg_tokens=sum(r.get('completion_tokens') or 0 for r in bg)
            planned=trace.get('planned_quarters',[])
            cells.append(dict(**tag,job=c['job'],uuid=c['uuid'],position=c['position'],**m,**actions,
                  target_tokens=target_tokens,background_tokens=bg_tokens,background_statuses=dict(Counter(r['status'] for r in bg)),
                  passed_quarters=sum(q['meets_loose'] for q in phase_rows),max_quarter_p95_s=max(tails) if None not in tails else None,
                  mean_memory_mib=mean(mem) if mem else None,peak_memory_mib=max(mem,default=None),
                  queue_verified=all(r['coverage'] for r in gauge),mean_power_w=m['joules']/m['wall_s'] if m['joules'] else None,
                  planned_total_tokens=sum(r['predicted_total_tokens'] for r in planned) if planned else None,
                  planned_target_tokens=sum(r['predicted_target_tokens'] for r in planned) if planned else None,
                  source_burst_s=trace.get('azure_window',{}).get('longest_burst_s')))
            key='/'.join([stage,base.name,c['name']])
            sources[key]={str(f.relative_to(root)):sha(f) for f in [c['trace'],base/'done.json',server/'command.json',
                      server/'server.log',cell/'server.jsonl',cell/'gpu.jsonl',cell/'jobs.jsonl']}
    return cells,grades,quarters,timings,sources


def signature(r):
    return (r['stage'],r['rate'],r['shape'],r['share'],r['cache'],r['policy'])


def timing_summary(timings):
    keys=['queue_s','scheduled_to_first_s','generation_s','latency_s']
    grouped=defaultdict(list)
    for r in timings:grouped[(signature(r),r['stream'],r['delivery'])].append(r)
    out=[]
    for (condition,stream,delivery),rows in grouped.items():
        base={k:rows[0][k] for k in ('stage','rate','shape','share','cache','policy')}
        record=dict(**base,stream=stream,delivery=delivery,n=len(rows),
                    complete_timing=sum(all(r[k] is not None for k in keys) for r in rows))
        for k in keys:
            good=[r[k] for r in rows if r[k] is not None];record['valid_'+k]=len(good)
            record['median_'+k]=median(good) if good else None
        out.append(record)
    return out


def paired_burst_timing(timings):
    by=defaultdict(dict)
    for r in timings:
        if r['stage']=='bursts' and r['stream']=='background':by[(r['cache'],r['seed'],r['event'])][r['shape']]=r
    subsets=defaultdict(list)
    for (cache,_,_),pair in by.items():
        if len(pair)!=2:raise ValueError('Unpaired Azure payload')
        a,b=pair['long'],pair['short']
        if a['delivery']==b['delivery']:continue
        if {a['delivery'],b['delivery']}!={'timely','late'}:continue
        late,fast=(a,b) if a['delivery']=='late' else (b,a)
        subsets[(cache,late['shape'])].append((late,fast))
    out=[]
    for (cache,shape),pairs in subsets.items():
        row=dict(cache=cache,late_shape=shape,n=len(pairs))
        for k in ('queue_s','scheduled_to_first_s','generation_s','latency_s'):
            vals=[a[k]-b[k] for a,b in pairs if a[k] is not None and b[k] is not None]
            row['valid_'+k]=len(vals);row['median_delta_'+k]=median(vals) if vals else None
        out.append(row)
    return out


def comparisons(p, cells, grades):
    groups=defaultdict(list);answers=defaultdict(list)
    for c in cells:groups[signature(c)].append(c)
    for g in grades:answers[signature(g)].append(g)
    conditions={}
    for key,rows in groups.items():
        c=pooled(rows)
        for k in ('background_tokens','capped','capped_with_wait','waiting_decisions','overrides','stale'):
            c[k]=sum(row[k] for row in rows)
        c['actual_target_share']=c['target_tokens']/(c['background_tokens']+c['target_tokens'])
        c['all_output_tokens']=c['background_tokens']+c['target_tokens']
        predicted=[row['planned_total_tokens'] for row in rows]
        c['planned_total_tokens']=sum(predicted) if None not in predicted else None
        c['all_power_cells']=all(row['joules'] is not None for row in rows)
        conditions[key]=dict(zip(('stage','rate','shape','share','cache','policy'),key),**c)
    pairs=[]
    for key in groups:
        stage,rate,shape,share,factor,policy=key
        if stage in ('boundary','bursts') and factor==2:pairs.append(('double_vs_original',key,(stage,rate,shape,share,1,policy)))
        if stage=='bursts' and shape=='long':pairs.append(('long_vs_short_bursts',key,(stage,rate,'short',share,factor,policy)))
        if stage=='routing' and policy=='queue-midpoint':
            for other in ('2048','blind-midpoint'):pairs.append(('queue_vs_'+('fixed' if other=='2048' else 'random'),key,(stage,rate,shape,share,factor,other)))
        if stage=='routing' and policy=='blind-midpoint':pairs.append(('random_vs_fixed',key,(stage,rate,shape,share,factor,'2048')))
    effects=[]
    for label,left,right in pairs:
        a,b=conditions[left],conditions[right]
        rows_a={x['seed']:x for x in groups[left]};rows_b={x['seed']:x for x in groups[right]}
        if rows_a.keys()!=rows_b.keys():raise ValueError('Unmatched panel set')
        paired={}
        for seed,x in rows_a.items():
            y=rows_b[seed]
            paired[str(seed)]=dict(relative_goodput=x['whole_server_goodput']/y['whole_server_goodput']-1,
                  timely_gap=x['timely']-y['timely'],eventual_gap=x['correct']-y['correct'],
                  background_gap=x['timely_background']-y['timely_background'])
        ranges=[v['relative_goodput'] for v in paired.values()]
        effects.append(dict(comparison=label,stage=left[0],rate=left[1],shape=left[2],share=left[3],cache=left[4],policy=left[5],
            relative_goodput=a['goodput']/b['goodput']-1,range=[min(ranges),max(ranges)],by_seed=paired,
            timely_accuracy=accuracy_difference(answers[left],answers[right],'timely',p['bootstrap_draws'],p['bootstrap_seed']),
            eventual_accuracy=accuracy_difference(answers[left],answers[right],'correct',p['bootstrap_draws'],p['bootstrap_seed']),
            relative_target_tokens=a['target_tokens']/b['target_tokens']-1))
    routing={}
    selected=[c for c in conditions.values() if c['stage']=='routing']
    if selected:
        fixed={c['share']:c for c in selected if c['policy']=='2048'}
        if set(fixed)=={10,20}:
            ratio=fixed[20]['all_output_tokens']/fixed[10]['all_output_tokens']-1
            shares={str(s):c['actual_target_share'] for s,c in fixed.items()}
            routing=dict(realized_fixed_shares=shares,relative_fixed_demand_change=ratio,
                pooled_demand_matched=abs(ratio)<=.05 and all(abs(float(s)/100-v)<=.02 for s,v in shares.items()))
        decisions={}
        for share in fixed:
            free=next(c for c in selected if c['share']==share and c['policy']=='queue-midpoint')
            ev={e['comparison']:e for e in effects if e['stage']=='routing' and e['share']==share}
            ef=ev['queue_vs_fixed']
            decisions[str(share)]=dict(positive_vs_fixed=ef['relative_goodput']>0,
                   positive_vs_random=ev['queue_vs_random']['relative_goodput']>0,
                   timely_guard=ef['timely_accuracy']['ci95'][0]>=-.05,eventual_guard=ef['eventual_accuracy']['ci95'][0]>=-.05,
                   all_background_quarters=free['feasible'])
        routing['registered_checks']=decisions
    return list(conditions.values()),effects,routing


def save_timing_csv(path, rows):
    if not rows:return
    with gzip.open(path,'wt',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def report(study, stages, output, complete=False):
    from capacity_extensions import select_rate
    root=Path(study['root']);inp=root/'inputs';sys.path.insert(0,str(inp/'source'))
    p=read(inp/'protocol.json')
    cells,grades,quarters,timings,sources=collect(study,stages)
    expected={'boundary':24,'bursts':16,'routing':24}
    if complete and any(sum(c['stage']==stage for c in cells)!=expected[stage] for stage in stages):
        raise ValueError('All registered matched blocks must finish for the final report')
    conditions,effects,routing=comparisons(p,cells,grades)
    selection=select_rate(study) if len(list((root/'blocks').glob('*/done.json')))==12 else None
    for stage in ('bursts','routing'):
        state=root/stage/'selection.json'
        if state.exists() and read(state)!=selection:raise ValueError('Follow-up selected a different boundary')
    timing=timing_summary(timings)
    result=dict(complete=all(sum(c['stage']==stage for c in cells)==expected[stage] for stage in stages),
           stages=stages,cells=len(cells),unique_questions=len({g['question'] for g in grades}),
           target_offers=len(grades),background_offers=sum(c['background_offers'] for c in cells),quarters=len(quarters),
           deadline_s=p['deadline_s'],selection=selection,conditions=conditions,contrasts=effects,routing=routing,
           request_timings=timing,paired_burst_timing=paired_burst_timing(timings))
    output.mkdir(parents=True,exist_ok=True)
    write(output/'result.json',result)
    if cells:
        save_csv(output/'cells.csv',cells);save_csv(output/'targets.csv',grades);save_csv(output/'quarters.csv',quarters)
        save_csv(output/'conditions.csv',conditions);save_csv(output/'timing-summary.csv',timing)
        save_timing_csv(output/'request-timing.csv.gz',timings)
    write(output/'raw-sources.json',dict(inputs=sha(inp/'SHA256.json'),extension=sha(root/'extension/SHA256.json'),
                auditor=sha(Path(__file__)),cells=sources))
    print(f"Audited {len(cells)} matched cells, {len(grades)} target offers, {result['background_offers']} background offers and {len(quarters)} interval p95 checks.")
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('study',type=Path)
    parser.add_argument('--stages',nargs='+',choices=['boundary','bursts','routing'],default=['boundary','bursts','routing'])
    parser.add_argument('--output',type=Path);parser.add_argument('--complete',action='store_true')
    args=parser.parse_args();study=read(args.study);report(study,args.stages,args.output or Path(study['curated_output']),args.complete)
