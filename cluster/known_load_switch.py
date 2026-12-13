"""Frozen known-load experiment; uses repository serving and answer generation."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import time

CONDITIONS=['control','fixed-direct','fixed-reasoning','known-load','matched-random']
SEEDS=[2026121201,2026121202,2026121203]

def write(path,obj):
    Path(path).write_text(json.dumps(obj,indent=2)+'\n')

def assignments(ids,seed,condition,reverse=False):
    if condition=='fixed-reasoning': return dict.fromkeys(ids,2048)
    if condition in ('control','fixed-direct'): return dict.fromkeys(ids,0)
    if condition=='known-load':
        return {q:2048 if (i//15)%2==int(reverse) else 0 for i,q in enumerate(ids)}
    if condition!='matched-random': raise ValueError(condition)
    deep=set(random.Random(f'{seed}:blind').sample(list(ids),len(ids)//2))
    return {q:2048 if q in deep else 0 for q in ids}

def background_summary(rows):
    groups={}
    for r in rows:
        if r['stream']=='background' and r['measured']:
            groups.setdefault(r['phase'],[]).append(r)
    phases={}
    for phase,group in groups.items():
        values=sorted(r['latency_s'] if r['status']=='completed' else math.inf for r in group)
        p95=values[math.ceil(.95*len(values))-1]
        phases[phase]=dict(count=len(group),p95_s=p95,passes=p95<=30,
                           timely=sum(v<=30 for v in values))
    return dict(phases=phases,all_pass=bool(phases) and all(p['passes'] for p in phases.values()))

def pipeline_imports():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tcr_pipeline_full/tcr_pipeline'))
    import matched_real_answers as real
    import matched_serving as serving
    return real,serving

def build_trace(questions,background,seed,light,high,reverse):
    real,_=pipeline_imports()
    phases=[dict(phase='warmup',rate_label='light',rate_rps=light,start_s=0,end_s=20)]
    for i in range(4):
        low=i%2==int(reverse)
        phases.append(dict(phase=f'p{i+1}',rate_label='light' if low else 'high',rate_rps=light if low else high,
                           start_s=20+50*i,end_s=70+50*i))
    return real.make_trace(questions,background,[512],0,seed,0,20,200,phases=phases)

def run(args):
    real,serving=pipeline_imports()
    data=json.loads(args.input.read_text())
    out=args.out;out.mkdir(parents=True,exist_ok=False)
    write(out/'input.json',data)
    status=dict(status='running',completed=[],partial=[],started=time.time())
    write(out/'execution.json',status)
    tokenizer=real.load_tokenizer()
    background=data['background']
    if args.qualify_pressure:
        from pressure_qualification import qualify
        q=qualify(background,args.url,out/'qualification',args.deadline_epoch,real,serving,write)
        if q['status']!='qualified':
            status.update(status=q['status'],finished=time.time())
            write(out/'execution.json',status)
            return
        light,high=q['light'],q['chosen']
        write(out/'calibration.json',dict(method='background pressure with two confirmation seeds',light=light,high=high,
              deadline_background_s=30,deadline_target_s=87))
        seeds=[2026121301,2026121302,2026121303]
    else:
        # Fixed 64-request calibration; throughput proxy only, no outcome-based searching.
        trace=serving.generate_trace({'0':[512]},background,2026121200,0,0,0,1,1)
        trace['duration_s']=0
        trace['events']=[dict(id=f'cal-{i}',stream='background',at_s=0,measured=True,phase='calibration',
                             prompt_index=i%len(background),lengths={'0':[512]}) for i in range(64)]
        serving.wait_idle(args.url,timeout_s=30)
        telemetry=[]
        rows=serving.run_cell(trace,args.url,'m',0,0,0,timeout_s=120,drain_s=120,max_inflight=256,telemetry=telemetry)
        write(out/'calibration-rows.json',rows);write(out/'calibration-telemetry.json',telemetry)
        if any(r['status']!='completed' for r in rows):raise RuntimeError('Calibration transport failed')
        elapsed=max(r['latency_s'] for r in rows)
        c=64/elapsed
        write(out/'calibration.json',dict(finite_burst_proxy_rps=c,light=.25*c,high=.85*c,deadline_background_s=30,deadline_target_s=87))
        light,high=.25*c,.85*c
        seeds=SEEDS
    for panel,seed in enumerate(seeds):
        # Five cells: 20 warmup + 200 offers + 120 drain + two 30s idle waits.
        if args.deadline_epoch-time.time()<5*400+30:
            status['status']='partial_deadline';break
        questions=data['panels'][panel]
        trace=build_trace(questions,background,seed,light,high,panel==1)
        ids=[r['question_id'] for r in trace['events'] if r['stream']=='target']
        order=CONDITIONS[panel:]+CONDITIONS[:panel]
        folder=out/f'panel-{panel+1}';folder.mkdir()
        write(folder/'trace.json',trace)
        maps={cond:assignments(ids,seed,cond,panel==1) for cond in order}
        write(folder/'assignments.json',maps)
        write(folder/'order.json',order)
        for condition in order:
            print(f'CELL_START panel={panel+1} condition={condition}',flush=True)
            status['current']=dict(panel=panel+1,condition=condition)
            write(out/'execution.json',status)
            serving.wait_idle(args.url,timeout_s=30)
            telemetry=[]
            runner=real.make_runner(trace,questions,tokenizer,args.url,'m')
            def routed(event,n,budget,remaining):
                if event['stream']=='target':budget=maps[condition][event['question_id']]
                result=runner(event,n,budget,remaining)
                if event['stream']=='target':result.update(assigned_budget=budget,condition=condition)
                return result
            start=time.monotonic()
            rows=serving.run_cell(trace,args.url,'m',0 if condition=='control' else 1,0,0,timeout_s=120,
                    drain_s=120,max_inflight=256,telemetry=telemetry,job_runner=routed,
                    admission_offsets=[r['at_s'] for r in trace['events']])
            seconds=time.monotonic()-start
            write(folder/(condition+'-rows.json'),rows)
            write(folder/(condition+'-telemetry.json'),telemetry)
            write(folder/(condition+'-summary.json'),dict(elapsed_s=seconds,background=background_summary(rows)))
            serving.wait_idle(args.url,timeout_s=30)
            status['completed'].append(dict(panel=panel+1,condition=condition,elapsed_s=seconds))
            write(out/'execution.json',status)
            print(f'CELL_DONE panel={panel+1} condition={condition} seconds={seconds:.1f}',flush=True)
        status.pop('current',None)
    else: status['status']='complete'
    status['finished']=time.time()
    write(out/'execution.json',status)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--qualify-pressure',action='store_true')
    p.add_argument('--url',default='http://127.0.0.1:8001');p.add_argument('--deadline-epoch',type=float,required=True)
    a=p.parse_args()
    try:run(a)
    except BaseException as e:
        if a.out.exists():write(a.out/'failure.json',dict(type=type(e).__name__,error=str(e),time=time.time()))
        raise
