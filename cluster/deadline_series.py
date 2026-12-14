"""Two-panel confirmatory stage; causal quota control and frozen conditional follow-up."""
import argparse
import json
from pathlib import Path
import random
import sys
import threading
import time

CONDITIONS=['control','fixed-direct','fixed-reasoning','known-load','realtime-quota','matched-random']

def order(stage,panel):
    k=((stage-1)*2+panel)%6
    return CONDITIONS[k:]+CONDITIONS[:k]

def next_branch(stages):
    gain=sum(s['oracle']-s['random'] for s in stages)/sum(s['n'] for s in stages)
    return 'fast' if gain>=.03 and all(s['oracle']>s['random'] for s in stages) else 'constant-low'

class RealtimeQuota:
    def __init__(self,total,quota,threshold):
        self.total,self.quota,self.threshold=total,quota,threshold
        self.used=0;self.decisions={};self.lock=threading.Lock()
    def choose(self,q,signal):
        with self.lock:
            if q in self.decisions:return self.decisions[q]
            fresh=signal is not None and 0<=signal['age']<=2.5
            deep=fresh and signal['waiting']==0 and signal['running']<self.threshold
            reason='low current load' if deep else 'stale/missing' if not fresh else 'high current load'
            needed=self.quota-self.used;remaining=self.total-len(self.decisions)
            if needed==0:deep=False;reason='quota exhausted'
            elif needed==remaining:deep=True;reason='quota completion'
            self.used+=int(deep)
            self.decisions[q]=(2048 if deep else 0,reason)
            return self.decisions[q]

def latest_signal(samples,now):
    for sample in reversed(list(samples)):
        g=sample.get('gauges',{})
        if sample['at_s']<=now and all(k in g for k in ('vllm:num_requests_running','vllm:num_requests_waiting')):
            return dict(age=now-sample['at_s'],running=g['vllm:num_requests_running'],waiting=g['vllm:num_requests_waiting'])
    return None

def make_trace(real,questions,background,seed,high,reverse,mode):
    length=25 if mode=='fast' else 50
    phases=[dict(phase='warmup',rate_label='light',rate_rps=1.,start_s=0,end_s=20)]
    for i in range(200//length):
        low=i%2==int(reverse)
        phases.append(dict(phase=f'p{i+1}',rate_label='light' if low else 'high',rate_rps=1. if low or mode=='constant-low' else high,
                           start_s=20+i*length,end_s=20+(i+1)*length))
    trace=real.make_trace(questions,background,[512],0,seed,0,20,200,phases=phases)
    if mode=='fast':
        # Balance 60 offers across eight phases without placing targets on phase boundaries.
        targets=[e for e in trace['events'] if e['stream']=='target']
        index=0
        for phase,count in zip(phases[1:],[8,7,7,8,8,7,7,8]):
            for j in range(count):
                targets[index].update(at_s=phase['start_s']+(j+.5)*25/count,
                    phase=phase['phase'],phase_rate=phase['rate_label'])
                index+=1
        trace['events'].sort(key=lambda e:(e['at_s'],e['id']))
    return trace

def assignment_maps(trace,seed):
    targets=[e for e in trace['events'] if e['stream']=='target']
    ids=[e['question_id'] for e in targets]
    oracle={e['question_id']:2048 if e['phase_rate']=='light' else 0 for e in targets}
    assert len(ids)==60 and sum(v==2048 for v in oracle.values())==30
    deep=set(random.Random(f'{seed}:blind').sample(ids,30))
    return {'known-load':oracle,'matched-random':{q:2048 if q in deep else 0 for q in ids},
            'fixed-direct':dict.fromkeys(ids,0),'fixed-reasoning':dict.fromkeys(ids,2048),'control':dict.fromkeys(ids,0)}

def grade_stage(out,gold,stage,mode):
    import math_verify
    from answer_scoring import is_correct
    from known_load_switch import background_summary,write
    from report_known_load_switch import score
    cells=[];targets=[];controls_valid=True;transports_valid=True
    for folder in sorted(out.glob('panel-*')):
        trace=json.loads((folder/'trace.json').read_text())
        for condition in CONDITIONS:
            p=folder/(condition+'-rows.json')
            if not p.exists():return dict(status='incomplete',continue_series=False)
            rows=json.loads(p.read_text())
            summary=json.loads((folder/(condition+'-summary.json')).read_text())
            answers,metrics=score(rows,gold,summary['elapsed_s'],is_correct)
            if condition!='control' and len(answers)!=60:raise ValueError('Incomplete target offers')
            bg=background_summary(rows)
            targets.extend(dict(panel=folder.name,condition=condition,**r) for r in answers)
            cells.append(dict(panel=folder.name,condition=condition,**metrics,background=bg))
            transports_valid &= not any(r['status'] in ('error','timeout','drop','censored') for r in rows)
            if condition=='control':
                samples=json.loads((folder/(condition+'-telemetry.json')).read_text())
                high=[]
                for phase in trace['schedule'][1:]:
                    if phase['rate_label']!='high':continue
                    waits=[s['gauges']['vllm:num_requests_waiting'] for s in samples if phase['start_s']<=s['at_s']<phase['end_s'] and 'vllm:num_requests_waiting' in s.get('gauges',{})]
                    high.append(len(waits)>=.85*(phase['end_s']-phase['start_s']) and sum(w>0 for w in waits)/max(1,len(waits))>=.2)
                controls_valid &= bg['all_pass'] and (mode=='constant-low' or any(high))
    complete=len(cells)==12
    decision=dict(status='complete' if complete else 'incomplete',stage=stage,mode=mode,controls_valid=bool(controls_valid),
                  transports_valid=bool(transports_valid),continue_series=bool(complete and controls_valid and transports_valid),
                  oracle=sum(r['correct_30s'] for r in cells if r['condition']=='known-load'),
                  random=sum(r['correct_30s'] for r in cells if r['condition']=='matched-random'),
                  realtime=sum(r['correct_30s'] for r in cells if r['condition']=='realtime-quota'),n=120)
    write(out/'scored-targets.json',targets);write(out/'scored-cells.json',cells)
    return decision

def run(args):
    from known_load_switch import pipeline_imports,write,background_summary
    from pressure_qualification import qualify
    real,serving=pipeline_imports()
    data=json.loads(args.input.read_text());out=args.out;out.mkdir(parents=True,exist_ok=False)
    stage=args.stage;mode=args.mode
    write(out/'input.json',data)
    state=dict(status='running',stage=stage,mode=mode,completed=[])
    write(out/'execution.json',state)
    tokenizer=real.load_tokenizer()
    q=qualify(data['background'],args.url,out/'qualification',args.deadline_epoch,real,serving,write,
              reserve_s=4830,seed_base=2026121400+stage*100)
    if q['status']!='qualified':
        state['status']=q['status'];write(out/'execution.json',state)
        write(out/'decision.json',dict(status=q['status'],continue_series=False));return
    write(out/'calibration.json',dict(light=1,high=q['chosen'],realtime_threshold=data['threshold']))
    panels=data['stages'][str(stage)]['panels']
    for panel,questions in enumerate(panels):
        if args.deadline_epoch-time.time()<2430:
            state['status']='partial_deadline';break
        seed=20261214000+stage*100+panel
        trace=make_trace(real,questions,data['background'],seed,q['chosen'],panel==1,mode)
        maps=assignment_maps(trace,seed)
        folder=out/f'panel-{panel+1}';folder.mkdir()
        write(folder/'trace.json',trace);write(folder/'assignments.json',maps);write(folder/'order.json',order(stage,panel))
        for condition in order(stage,panel):
            print('CELL_START',stage,panel+1,condition,flush=True)
            state['current']=dict(panel=panel+1,condition=condition);write(out/'execution.json',state)
            serving.wait_idle(args.url,timeout_s=30)
            telemetry=[];runner=real.make_runner(trace,questions,tokenizer,args.url,'m')
            policy=RealtimeQuota(60,30,data['threshold'])
            start=time.monotonic()
            def routed(event,n,budget,remaining):
                signal=None;reason='frozen assignment'
                if event['stream']=='target':
                    if condition=='realtime-quota':
                        signal=latest_signal(telemetry,time.monotonic()-start)
                        budget,reason=policy.choose(event['question_id'],signal)
                    else:budget=maps[condition][event['question_id']]
                result=runner(event,n,budget,remaining)
                if event['stream']=='target':result.update(assigned_budget=budget,condition=condition,policy_signal=signal,policy_reason=reason)
                return result
            rows=serving.run_cell(trace,args.url,'m',0 if condition=='control' else 1,0,0,timeout_s=120,drain_s=120,
                 max_inflight=256,telemetry=telemetry,job_runner=routed,admission_offsets=[e['at_s'] for e in trace['events']])
            elapsed=time.monotonic()-start
            write(folder/(condition+'-rows.json'),rows);write(folder/(condition+'-telemetry.json'),telemetry)
            write(folder/(condition+'-summary.json'),dict(elapsed_s=elapsed,background=background_summary(rows)))
            serving.wait_idle(args.url,timeout_s=30)
            state['completed'].append(dict(panel=panel+1,condition=condition,elapsed_s=elapsed));write(out/'execution.json',state)
            print('CELL_DONE',stage,panel+1,condition,elapsed,flush=True)
        state.pop('current',None)
    else:state['status']='complete'
    write(out/'execution.json',state)
    decision=grade_stage(out,data['gold'],stage,mode)
    write(out/'decision.json',decision)
    print('STAGE_DECISION',json.dumps(decision),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--stage',type=int,choices=[1,2,3],required=True);p.add_argument('--mode',choices=['standard','fast','constant-low'],required=True)
    p.add_argument('--url',default='http://127.0.0.1:8001');p.add_argument('--deadline-epoch',type=float,required=True)
    a=p.parse_args()
    try:run(a)
    except BaseException as e:
        if a.out.exists():(a.out/'failure.json').write_text(json.dumps(dict(error=str(e),type=type(e).__name__)))
        raise
