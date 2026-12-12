import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'cluster'))
from burst_interference import background_trace, groups
from report_burst_interference import quality, select_followup
from run_burst_interference import starts
from serve_burst_interference import assign_replicas, run_requests


def test_background_control_and_gpu_budget():
    events=[dict(id=str(i),stream='target' if i==1 else 'background',measured=i>0,at_s=4)
            for i in range(4)]
    bg=background_trace(dict(events=events,target_count=1,target_rate=.1,predicted_target_share=.1))
    assert bg['events']==[events[0],events[2],events[3]] and bg['target_count']==0
    assert assign_replicas(events,2)=={'0':0,'1':1,'2':0,'3':1}
    spec=dict(groups=groups())
    for stage,limit in [('primary',12),('deferral',8),('confirmation',8),('capacity',6),('repeat',6)]:
        assert sum(starts(spec,n) for n,g in spec['groups'].items() if g['stage']==stage)==limit
    for n in (3,4):
        gs=spec['groups']
        assert gs[f'primary-e{n}-r1']['arms']==gs[f'primary-e{n}-r2']['arms'][::-1]


@pytest.mark.parametrize('scenario,expected',[
    ('pass','confirmation'),('target cost','deferral'),('quality','deferral'),
    ('background burst','capacity'),('inconsistent','repeat')])
def test_only_one_followup_on_complete_repetitions(scenario,expected):
    qs=[]
    for w in ('old-3','old-4'):
        for rep in (1,2):
            for arm in ('mixed2048','mixed1536','background'):
                for i in range(1,13):
                    failed=w=='old-4' and i==10 and (arm=='mixed2048' or
                        (arm=='mixed1536' and scenario in ('target cost','background burst')) or
                        (arm=='background' and scenario=='background burst') or
                        (arm=='background' and rep==1 and scenario=='inconsistent'))
                    qs.append(dict(window=w,arm=arm,repetition=rep,phase=f'interval-{i}',meets_loose=not failed))
    q={k:dict(ci95=[-.1 if scenario=='quality' else 0,.1]) for k in ('timely','correct')}
    assert select_followup(qs,q,-.05)[0]==expected
    with pytest.raises(ValueError):
        select_followup(qs[:-1],q,-.05)


def test_question_bootstrap_keeps_repetition_pairs():
    g=[dict(arm=arm,window='old-4',event=str(i),question=str(i),repetition=rep,
            correct=True,timely=(i%2==0 or arm=='mixed2048'))
       for i in range(6) for rep in (1,2) for arm in ('mixed2048','mixed1536')]
    q=quality(g,'mixed1536',draws=400)
    assert q['timely']['difference']==-.5 and q['correct']['ci95']==[0,0]
    assert q['unique_questions']==6 and q['paired_offers']==12
    with pytest.raises(ValueError):
        quality(g[:-1],'mixed1536',draws=10)


@pytest.mark.parametrize('arm,nrep', [('mixed1536',1),('background',1),('replicas2',2),('queue-delay',1),('blind-delay',1)])
def test_open_loop_with_mock_transport(tmp_path,monkeypatch,arm,nrep):
    import matched_real_answers
    import matched_serving
    import profiling_pass
    class Monitor:
        def __init__(self,*args,**kwargs):
            self.server=[]
        def start(self):
            self.t0=time.monotonic()
        def stop(self):
            pass
    def mk(trace,questions,tokenizer,url,model):
        def request(event,n,budget,remaining):
            return dict(status='completed',completion_tokens=1,destination=url,test_cap=event.get('shallow_cap',2048))
        return request
    monkeypatch.setattr(matched_real_answers,'make_runner',mk)
    monkeypatch.setattr(matched_real_answers,'server_process_start',lambda u:1)
    monkeypatch.setattr(matched_serving,'wait_idle',lambda u:None)
    monkeypatch.setattr(profiling_pass,'Sampler',Monitor)
    trace=dict(seed=17,warmup_s=0,duration_s=.035,events=[
        dict(id=str(i),question_id=str(i),stream='background' if arm=='background' or i%2==0 else 'target',
             at_s=i*.002,measured=True) for i in range(8)])
    urls=[f'replica-{i}' for i in range(nrep)]
    run_requests(trace,urls,[],None,dict(reference_budget=1024),arm,
                 dict(hold_fraction=1/3,max_signal_age_s=5,hold_s=.006),tmp_path)
    raw=[json.loads(l) for l in (tmp_path/'jobs.jsonl').read_text().splitlines()]
    assert len(raw)==8 and all(r['status']=='completed' and r['destination']==urls[i%nrep]
                               and r['latency_s']==pytest.approx(r['finished_at_s']-r['at_s']) for i,r in enumerate(raw))
    assert all(r['test_cap']==(1536 if arm=='mixed1536' and r['stream']=='target' else 2048) for r in raw)
    held=[r for r in raw if r['requested_hold_s']]
    assert len(held)==(1 if arm.endswith('delay') else 0)
    assert all(r['stream']=='target' and r['dispatched_at_s']>=r['at_s']+.006 for r in held)
