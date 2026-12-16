"""Background-only qualification, before answer-policy evaluation; no quality labels."""
import math
import time

RATES=(4.,6.,8.,10.,12.,16.)
LIGHT=1.

def assess(samples,rows):
    valid=[(r['at_s'],r['gauges']['vllm:num_requests_waiting']) for r in samples
           if 'vllm:num_requests_waiting' in r.get('gauges',{})]
    high=[(t,w) for t,w in valid if 20<=t<70]
    low=[(t,w) for t,w in valid if 70<=t<120]
    tail=[w for t,w in low if t>=110]
    longest=0.;first=None;previous=None
    for t,w in high:
        if w<=0:first=None
        else:
            if first is None or previous is None or t-previous>1.75:first=t
            longest=max(longest,t-first)
        previous=t
    fraction=sum(w>0 for t,w in high)/len(high) if high else 0
    phases={}
    for phase in ('pressure','recovery'):
        group=[r for r in rows if r['stream']=='background' and r.get('measured') and r['phase']==phase]
        values=sorted(r.get('latency_s',math.inf) if r['status']=='completed' else math.inf for r in group)
        phases[phase]=values[math.ceil(.95*len(values))-1] if values else math.inf
    coverage=len(high)>=43 and len(low)>=43
    recovered=len(tail)>=8 and sum(w==0 for w in tail)/len(tail)>=.9
    completed=all(r['status']=='completed' for r in rows)
    qualified=coverage and fraction>=.2 and longest>=5 and recovered and completed and max(phases.values())<=30
    return dict(qualified=qualified,high_samples=len(high),low_samples=len(low),coverage=coverage,
        high_waiting_fraction=fraction,longest_waiting_s=longest,recovered=recovered,all_completed=completed,
        phase_p95_s=phases,waiting_max=max((w for t,w in valid),default=None))

def qualify(background,url,out,deadline_epoch,real,serving,write, *, reserve_s=4030, seed_base=2026121300):
    out.mkdir()
    result=dict(status='running',light=LIGHT,candidates=list(RATES),trials=[],chosen=None)
    stop=min(time.time()+1800,deadline_epoch-reserve_s)
    def trial(rate,seed,label):
        # Preserve a bounded qualification budget and room for two complete matched panels.
        if stop-time.time()<300:return None
        phases=[dict(phase='warmup',rate_label='light',rate_rps=LIGHT,start_s=0,end_s=20),
                dict(phase='pressure',rate_label='high',rate_rps=rate,start_s=20,end_s=70),
                dict(phase='recovery',rate_label='light',rate_rps=LIGHT,start_s=70,end_s=120)]
        trace=real.piecewise_background([512],background,0,seed,phases)
        trace.update(warmup_s=20,duration_s=100,schedule=phases)
        for e in trace['events']:
            p=real.phase_of(phases,e['at_s']);e.update(measured=e['at_s']>=20,phase=p['phase'])
        serving.wait_idle(url,timeout_s=30)
        telemetry=[]
        rows=serving.run_cell(trace,url,'m',0,0,0,timeout_s=120,drain_s=120,max_inflight=256,telemetry=telemetry,
                              admission_offsets=[e['at_s'] for e in trace['events']])
        write(out/(label+'-trace.json'),trace);write(out/(label+'-rows.json'),rows);write(out/(label+'-telemetry.json'),telemetry)
        a=assess(telemetry,rows);a.update(rate=rate,seed=seed,label=label)
        result['trials'].append(a);write(out/'qualification.json',result)
        print('QUALIFICATION',label,a,flush=True)
        serving.wait_idle(url,timeout_s=30)
        return a
    for i,rate in enumerate(RATES):
        screening=trial(rate,seed_base,f'screen-{i}')
        if screening is None:result['status']='unqualified_time';break
        if not screening['qualified']:continue
        # Freeze the first passing candidate; confirmation failure aborts, never search on test results.
        result['candidate']=rate
        checks=[trial(rate,seed_base+10+j,f'confirm-{j}') for j in range(2)]
        if all(c is not None and c['qualified'] for c in checks):
            result.update(status='qualified',chosen=rate)
        else:result['status']='unqualified_confirmation'
        break
    else:result['status']='unqualified_no_candidate'
    write(out/'qualification.json',result)
    return result
