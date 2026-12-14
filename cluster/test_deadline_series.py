import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('series',Path(__file__).with_name('deadline_series.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_quota_causal_and_stale_fallback():
    q=m.RealtimeQuota(6,3,12)
    assert q.choose('a',None)[0]==0
    assert q.choose('b',dict(age=3,running=0,waiting=0))[0]==0
    assert q.choose('c',dict(age=0,running=2,waiting=0))[0]==2048
    assert q.choose('d',dict(age=0,running=32,waiting=3))[0]==0
    assert q.choose('e',None)[0]==2048
    assert q.choose('f',None)[0]==2048
    assert q.used==3
    assert q.choose('f',None)[0]==2048 and q.used==3

def test_no_future_metrics():
    samples=[dict(at_s=2,gauges={'vllm:num_requests_running':3,'vllm:num_requests_waiting':0}),dict(at_s=10,gauges={'vllm:num_requests_running':50,'vllm:num_requests_waiting':3})]
    assert m.latest_signal(samples,4)['running']==3
    assert m.latest_signal(samples,1) is None

def test_branch_not_selected_by_single_good_stage():
    assert m.next_branch([dict(oracle=42,random=40,n=60),dict(oracle=39,random=40,n=60)])=='constant-low'
    assert m.next_branch([dict(oracle=44,random=40,n=60),dict(oracle=43,random=40,n=60)])=='fast'

def test_orders_cover_every_condition():
    for stage in [1,2,3]:
        for panel in [0,1]:assert set(m.order(stage,panel))==set(m.CONDITIONS)

def test_all_waveforms_preserve_exact_quota():
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tcr_pipeline_full/tcr_pipeline'))
    import matched_real_answers as real
    questions=[dict(id=str(i),thinking='t',nothinking='n') for i in range(60)]
    for mode in ['standard','fast','constant-low']:
        for reverse in [False,True]:
            trace=m.make_trace(real,questions,[dict(thinking='t',nothinking='n')],12,10,reverse,mode)
            maps=m.assignment_maps(trace,12)
            assert sum(b==2048 for b in maps['known-load'].values())==30
            assert sum(b==2048 for b in maps['matched-random'].values())==30
            if mode=='constant-low':assert all(p['rate_rps']==1 for p in trace['schedule'])

def test_driver_completes_two_paired_panels_with_fake_server(tmp_path,monkeypatch):
    import json,sys,time
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    import known_load_switch as base
    import pressure_qualification as qualification
    real,_=base.pipeline_imports()
    q=[dict(id=str(i),thinking='t',nothinking='n') for i in range(120)]
    data=dict(stages={'1':{'panels':[q[:60],q[60:]]}},background=[dict(thinking='t',nothinking='n')],gold={str(i):'1' for i in range(120)},threshold=12)
    inp=tmp_path/'input.json';inp.write_text(json.dumps(data))
    def fake_run(trace,url,model,n,budget,ref,**kwargs):
        telemetry=kwargs['telemetry']
        for phase in trace['schedule']:
            for t in range(int(phase['start_s']),int(phase['end_s'])):
                telemetry.append(dict(at_s=t,gauges={'vllm:num_requests_waiting':2 if phase['rate_label']=='high' else 0,'vllm:num_requests_running':30 if phase['rate_label']=='high' else 2}))
        rows=[]
        for event in trace['events']:
            row=dict(event)
            if n==0 and event['stream']=='target':row['status']='not_offered_control'
            else:row.update(kwargs['job_runner'](event,1,0,120),latency_s=1.)
            rows.append(row)
        return rows
    fake_real=SimpleNamespace(load_tokenizer=lambda:None,make_trace=real.make_trace,
        make_runner=lambda *a:lambda e,n,b,r:dict(status='completed',pred='1',completion_tokens=10))
    fake_serving=SimpleNamespace(wait_idle=lambda *a,**k:None,run_cell=fake_run)
    monkeypatch.setattr(base,'pipeline_imports',lambda:(fake_real,fake_serving))
    monkeypatch.setattr(qualification,'qualify',lambda *a,**k:dict(status='qualified',chosen=10))
    out=tmp_path/'run'
    m.run(SimpleNamespace(input=inp,out=out,stage=1,mode='standard',url='fake',deadline_epoch=time.time()+7000))
    decision=json.loads((out/'decision.json').read_text())
    assert decision['continue_series'] and decision['n']==120
    for folder in out.glob('panel-*'):
        rows=json.loads((folder/'realtime-quota-rows.json').read_text())
        assert sum(r.get('assigned_budget')==2048 for r in rows)==30
