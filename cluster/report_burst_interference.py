"""Reconstruct scheduled arrivals, background interval tails, paired MATH quality and GPU cost."""
from collections import defaultdict
import hashlib
import math
from pathlib import Path
import shutil
import subprocess

import numpy as np

from burst_interference import require
from controller_report import phase_background, save_csv
from controller_study import read, sha, write
from report_admission_pacing import clock_audit, quantile, verify_server
from report_cap_ablation import json_rows
from report_capacity_confirmation import read_csv, write_gzip
from serve_burst_interference import assign_replicas


def quality(grades, candidate, reference='mixed2048', *, draws=10000, seed=20262309):
    def indexed(arm):
        batch=[r for r in grades if r['arm']==arm]
        index={(r['window'],r['repetition'],r['event']):r for r in batch}
        require(len(index)==len(batch) and index, 'Duplicate or empty paired MATH cohort')
        return index
    left,right=indexed(candidate),indexed(reference)
    require(left.keys()==right.keys(),'Unmatched MATH offers')
    sums=defaultdict(lambda:np.zeros(3))
    for key,l in left.items():
        r=right[key]
        require(l['question']==r['question'],'Unmatched paired question')
        sums[r['question']] += (int(l['timely'])-int(r['timely']),int(l['correct'])-int(r['correct']),1)
    arr=np.stack([sums[k] for k in sorted(sums)])
    rng=np.random.default_rng(seed)
    boots=[]
    for start in range(0,draws,200):
        ids=rng.integers(0,len(arr),size=(min(200,draws-start),len(arr)))
        sample=arr[ids].sum(axis=1)
        boots.extend(sample[:,:2]/sample[:,2,None])
    return dict(candidate=candidate, reference=reference, unique_questions=len(arr), paired_offers=len(left),
                **{name:dict(difference=float(arr[:,i].sum()/arr[:,2].sum()),
                        ci95=np.quantile(np.asarray(boots)[:,i],[.025,.975]).tolist())
                   for i,name in enumerate(('timely','correct'))})


def outcomes(intervals):
    passed=defaultdict(dict)
    for q in intervals:
        passed[q['window'],q['arm']].setdefault(q['repetition'],{})[q['phase']]=q['meets_loose']
    return passed


def select_followup(intervals, paired, margin):
    cells=outcomes(intervals)
    arms=('mixed2048','mixed1536','background')
    windows=['old-3','old-4']
    disagree=[]
    for w in windows:
        for arm in arms:
            reps=cells[w,arm]
            require(set(reps)=={1,2} and all(set(q)=={f'interval-{i}' for i in range(1,13)} for q in reps.values()),
                    'Primary comparison is incomplete')
            if reps[1]!=reps[2] and w not in disagree:
                disagree.append(w)
    if disagree:
        return 'repeat',disagree
    def clears(arm):
        return all(all(v.values()) for w in windows for v in cells[w,arm].values())
    if clears('mixed1536') and all(paired[k]['ci95'][0]>=margin for k in ('timely','correct')):
        return 'confirmation',[f'new-{i}' for i in range(1,5)]
    if clears('background'):
        return 'deferral',windows
    if not all(cells['old-4','background'][1].values()):
        return 'capacity',['old-4']
    return 'repeat',[w for w in windows if not all(cells[w,'background'][1].values())]


def audit_cell(root,spec,name,job,position,arm,devices):
    from answer_scoring import is_correct, last_boxed, norm_key
    from matched_real_answers import recorded_action
    group=spec['groups'][name]
    w=group['window']
    inp=root/'inputs'/w
    cfg,gold=read(inp/'protocol.json'),read(inp/'gold.json')
    trace=read(inp/('background.json' if arm=='background' else 'mixed.json'))
    base=root/'runs'/name/('job-'+job)
    out=base/f'{position}-{arm}'
    receipt=read(out/'done.json')
    count=2 if arm=='replicas2' else 1
    require(receipt==dict(arm=arm,position=position,job=job,replicas=count,input_sha256=spec['inputs_sha256']),'Wrong GPU receipt')
    require(len(devices)==group['gpus'] and len({d['uuid'] for d in devices})==len(devices) and
            all(d['vllm']=='0.32.0' and d['kv_cache_tokens_requested']==111328 for d in devices),
            'GPU placement, cache or inference engine changed')
    cfg_epochs=read(out/'clocks.json')
    wall=cfg_epochs['wall_s']
    require(math.isclose(wall,cfg_epochs['client_end_monotonic_s']-cfg_epochs['client_begin_monotonic_s']) and
            wall>=trace['duration_s']+trace['warmup_s']-.1, 'Missing serving wall time')
    waiting_max, signals, observed_preemptions=0,[],0
    for i,d in enumerate(devices[:count]):
        start=read(out/f'start-{i}.json')
        binding=read(out/f'worker-{i}'/'binding.json')
        require(start['uuid']==binding['uuid']==d['uuid'] and start['visible']==d['visible']==binding['visible'] and
                (not binding['observed_engine_uuids'] or binding['observed_engine_uuids']==[d['uuid']]),
                'Server placement differs from allocation')
        verify_server(out/f'worker-{i}',cfg,d,dict(job=job,uuid=d['uuid']))
        samples=[s for s in json_rows(out/f'server-{i}.jsonl') if 'vllm:generation_tokens_total' in s.get('metrics',{})]
        require(len(samples)>1 and samples[-1]['at_s']-samples[0]['at_s']>=trace['warmup_s']+trace['duration_s']-3,
                'Incomplete server telemetry')
        counters=[s['metrics']['vllm:num_preemptions_total'] for s in samples if 'vllm:num_preemptions_total' in s['metrics']]
        require(len(counters)>=2,'Missing preemption counter')
        observed_preemptions+=counters[-1]-counters[0]
        waiting_max=max(waiting_max,max(s['metrics'].get('vllm:num_requests_waiting',0) for s in samples))
        signals.append(samples)
    raw=json_rows(out/'jobs.jsonl')
    timings=clock_audit(raw,trace,None,cfg['target_cost'])
    routes=assign_replicas(trace['events'],count)
    meta=dict(group=name,window=w,repetition=group['repetition'],arm=arm)
    by_id={r['event']:r for r in timings}
    grades,raw_bg,holds=[],defaultdict(list),[]
    for event,row in zip(trace['events'],raw,strict=True):
        require(all(row.get(k)==v for k,v in event.items()),'An offer differs from the frozen trace')
        if 'replica' in row:
            require(row['replica']==routes[event['id']],'Request went to the wrong replica')
            dispatch=row['worker_dispatched_at_s']+row['send_monotonic_s']-row['worker_enter_monotonic_s']
            require(abs(row['dispatched_at_s']-dispatch)<1e-6,'Incorrect held-target dispatch clock')
        complete=row['status'] in ('completed','no_answer')
        require(not complete or 'replica' in row, 'Completed request lacks a destination')
        if not event['measured']:
            require(event['stream']=='background' and not row.get('requested_hold_s'),'Warmup changed')
            continue
        r=by_id[event['id']]
        elapsed=row['finished_at_s']-event['at_s'] if complete else math.inf
        require(event['phase']==f"interval-{1+int((event['at_s']-45)/50)}",'Cohort clock changed')
        r.update(meta,replica=routes[event['id']],requested_hold_s=row.get('requested_hold_s',0),
                 hold_reason=row.get('hold_reason'),hold_index=row.get('hold_index'))
        if event['stream']=='background':
            require(not r['requested_hold_s'],'A background request was deferred')
            raw_bg[event['phase']].append(elapsed if row['status']=='completed' else math.inf)
            r['useful']=row['status']=='completed' and elapsed<=spec['deadline_s']
            continue
        q=event['question_id']
        stages=[s for part in row.get('parts',[]) for s in part.get('stages',[])]
        cap=1536 if arm=='mixed1536' else 2048
        if stages or complete:
            require(len(stages)==1 and recorded_action(row)==('1:0+cap@1536' if cap==1536 else '1:0'),'Wrong target action')
            req=stages[0]['request']
            seed=int(hashlib.sha256(f"{trace['seed']}:{q}:0".encode()).hexdigest()[:8],16) % (2**31)
            require(req['seed']==seed and req['max_tokens']==cap and req['ignore_eos'] is False, 'Generation cap or seed differs')
        answer=None
        if complete:
            answer=last_boxed(stages[0]['response']['choices'][0]['text'])
            require(norm_key(answer)==norm_key(row.get('pred')), 'Stored MATH score differs from answer text')
        correct=bool(row['status']=='completed' and answer is not None and is_correct(gold[q],answer))
        timely=correct and elapsed<=spec['deadline_s']
        r['useful']=timely
        grades.append(dict(meta,event=event['id'],question=q,phase=event['phase'],correct=correct,timely=timely,
                           tokens=row.get('completion_tokens',0),status=row['status'],
                           prompt=stages[0]['request']['prompt'] if stages else None))
        if arm in ('queue-delay','blind-delay'):
            holds.append((q,r['requested_hold_s'],row.get('hold_index'),row.get('hold_signal'),row.get('hold_reason')))
            require(r['requested_hold_s'] in (0,spec['hold_s']) and (not complete or
                    row['send_monotonic_s']-row['worker_enter_monotonic_s']>=r['requested_hold_s']-.002),'Deferral duration changed')
        else:
            require(not r['requested_hold_s'],'Unexpected target deferral')
    if holds:
        from load_policy import QuotaCell
        from types import SimpleNamespace
        audit_rule=SimpleNamespace(name='math-hold',mode='queue' if arm=='queue-delay' else 'blind',
                    count=round(len(grades)*spec['hold_fraction']),max_age_s=spec['max_signal_age_s'],limited=True,standard=False)
        verify=QuotaCell(audit_rule,[g['question'] for g in grades],trace['seed'])
        require(sorted(h[2] for h in holds if h[2] is not None)==list(range(len(grades))),'Missing deferral decisions')
        for q,held,index,signal,reason in sorted(holds,key=lambda h:h[2]):
            chosen,why=verify.choose(signal,trace['seed'],q)
            require(bool(held)==chosen and why==reason and verify.decision_index(q)==index,'Deferral assignment differs')
        require(sum(h[1]>0 for h in holds)==audit_rule.count,'Deferral quota differs')
    bg=[r for r in timings if r['stream']=='background']
    intervals=[]
    for i in range(1,13):
        phase=f'interval-{i}'
        cohort=[r for r in bg if r['phase']==phase]
        q=phase_background(cohort,spec['deadline_s'])
        observed=sorted(raw_bg[phase])
        require(len(observed)==q['jobs']>0 and math.isclose(observed[math.ceil(.95*len(observed))-1],
                math.inf if q['unconditional_p95_s'] is None else q['unconditional_p95_s'],abs_tol=1e-7),'Independent interval audit differs')
        intervals.append(dict(meta,phase=phase,**q,engine_queue_p95_s=quantile(r['engine_queue_s'] for r in cohort),
                              dispatch_p95_s=quantile(r['dispatch_wait_s'] for r in cohort)))
    delivered=sum(r['useful'] for r in timings)
    worst=max(q['unconditional_p95_s'] if q['unconditional_p95_s'] is not None else math.inf for q in intervals)
    cell=dict(meta,job=job,position=position,replicas=count,allocated_gpus=len(devices),uuid='|'.join(d['uuid'] for d in devices[:count]),
              intervals=12,passed=sum(q['meets_loose'] for q in intervals),worst_s=worst if math.isfinite(worst) else None,
              background=len(bg),timely_background=sum(r['useful'] for r in bg),math=len(grades),
              timely_math=sum(g['timely'] for g in grades),correct_math=sum(g['correct'] for g in grades),
              target_tokens=sum(g['tokens'] for g in grades),delivered=delivered,wall_s=wall,goodput=delivered/wall,
              active_gpu_s=wall*count,reserved_gpu_s=wall*len(devices),deliveries_per_gpu_hour=delivered*3600/(wall*count),
              transport_failures=sum(r['status'] not in ('completed','no_answer') for r in timings),
              deferred=sum(h[1]>0 for h in holds),peak_waiting=waiting_max,preemptions=observed_preemptions)
    hashes={str(p.relative_to(root)):sha(p) for p in out.rglob('*') if p.is_file()}
    hashes[str((base/'hardware.json').relative_to(root))]=sha(base/'hardware.json')
    return cell,intervals,grades,timings,hashes


def aggregate(cells):
    rows=[]
    for arm in dict.fromkeys(c['arm'] for c in cells):
        batch=[c for c in cells if c['arm']==arm]
        row={k:sum(c[k] for c in batch) for k in ('passed','intervals','background','timely_background','math','timely_math',
            'correct_math','delivered','wall_s','active_gpu_s','reserved_gpu_s','transport_failures','deferred')}
        row.update(arm=arm,measured_cells=len(batch),worst_s=max(c['worst_s'] for c in batch)
                   if all(c['worst_s'] is not None for c in batch) else None,
                   goodput=row['delivered']/row['wall_s'],deliveries_per_gpu_hour=row['delivered']*3600/row['active_gpu_s'])
        rows.append(row)
    return rows


def accounting(entries):
    ids={j['job'] for j in entries.values()}
    fields='JobIDRaw,State%30,ExitCode,ElapsedRaw,AllocTRES,Start,End,NodeList'
    lines=subprocess.check_output(['sacct','-X','-n','-P','-j',','.join(ids),'-o',fields],text=True)
    return {parts[0]:dict(zip(('job','state','exit','seconds','tres','start','end','node'),parts,strict=True))
            for parts in (l.split('|') for l in lines.splitlines()) if parts[0] in ids}


def audit_stage(study,spec,stage,names,ledger):
    root=Path(study['root'])
    allocations=accounting({n:ledger[n] for n in names})
    cells,intervals,grades,times,hashes=[],[],[],[],{}
    for name in names:
        group=spec['groups'][name]
        job=ledger[name]['job']
        rec=allocations.get(job,{})
        require(rec.get('state')=='COMPLETED' and rec['exit']=='0:0' and
                f"gres/gpu:l40s={group['gpus']}" in rec['tres'].lower().split(','), 'GPU allocation incomplete: '+name)
        base=root/'runs'/name/('job-'+job)
        require(read(base/'complete.json')==dict(group=name,job=job,arms=group['arms'],gpus=group['gpus']),'Incomplete GPU group')
        for pos,arm in enumerate(group['arms'],1):
            c,q,g,t,h=audit_cell(root,spec,name,job,pos,arm,read(base/'hardware.json'))
            cells.append(c); intervals.extend(q); grades.extend(g); times.extend(t); hashes.update(h)
        if group['gpus']==2:
            require(cells[-1]['uuid'].split('|')[0]==cells[-2]['uuid'].split('|')[0],'Paired control moved devices')
    prompts={}
    for g in grades:
        if g['prompt'] is not None:
            require(prompts.setdefault(g['question'],g['prompt'])==g['prompt'],'MATH prompt differs between conditions')
    paired=[]
    if stage in ('primary','confirmation','repeat'):
        paired=[quality(grades,'mixed1536',draws=spec['bootstrap_draws'],seed=spec['bootstrap_seed'])]
    elif stage=='capacity':
        paired=[quality(grades,'replicas2',draws=spec['bootstrap_draws'],seed=spec['bootstrap_seed'])]
    elif stage=='deferral':
        paired=[quality(grades,'queue-delay','blind-delay',draws=spec['bootstrap_draws'],seed=spec['bootstrap_seed'])]
        prior=read_csv(root/'stages/primary/grades.csv.gz')
        for g in prior:
            g.update(repetition=int(g['repetition']),correct=g['correct']=='True',timely=g['timely']=='True')
        paired.extend(quality(grades+[g for g in prior if g['arm']=='mixed2048'],arm,draws=spec['bootstrap_draws'],
                              seed=spec['bootstrap_seed']) for arm in ('queue-delay','blind-delay'))
    next_stage,windows=select_followup(intervals,paired[0],spec['quality_margin']) if stage=='primary' else (None,[])
    out=root/'stages'/stage
    out.mkdir(parents=True,exist_ok=True)
    for file,data in [('cells.csv',cells),('intervals.csv',intervals),('grades.csv.gz',grades),('timings.csv.gz',times)]:
        (write_gzip if file.endswith('gz') else save_csv)(out/file,data)
    decision=dict(stage=stage,complete=True,protocol_sha256=sha(root/'protocol.json'),groups=names,
                  starts=sum(c['replicas'] for c in cells),measured_offers=len(times),conditions=aggregate(cells),
                  quality=paired,next_stage=next_stage,next_windows=windows,
                  allocated_gpu_hours=sum(int(allocations[ledger[n]['job']]['seconds'])*spec['groups'][n]['gpus']/3600 for n in names))
    write(out/'verification.json',dict(raw_sha256=hashes,accounting=allocations))
    write(out/'decision.json',decision)
    return decision
