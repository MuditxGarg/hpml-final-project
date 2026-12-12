import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'cluster'))
from capacity_workloads import azure_trace, routing_traces
import matched_real_answers


def test_background_preserves_per_request_timing_when_available(monkeypatch):
    timing={'queue_time_ms':120.,'time_to_first_token_ms':30.,'generation_time_ms':800.}
    trace={'seed':7,'prompts':[{'nothinking':'test','thinking':'test'}]}
    event={'stream':'background','prompt_index':0,'lengths':{'1024':[8]}}
    runner=matched_real_answers.make_runner(trace,[],None,'http://example.invalid','m')
    response={'usage':{'completion_tokens':8}}
    monkeypatch.setattr(matched_real_answers,'http',lambda *args: json.dumps(response))
    assert runner(event,1,1024,1)=={'status':'completed','completion_tokens':8}
    response['metrics']=timing
    assert runner(event,1,1024,1)['server_timing']==timing


def test_retimed_azure_arrivals_keep_payloads_and_reassign_clock_quarters():
    base={'warmup_s':45.,'events':[{'id':'warm','phase':'warmup','measured':False},
          {'id':'bg','phase':'interval-1','measured':True,'at_s':46.,'lengths':{'1024':[24]}},
          {'id':'q','phase':'interval-2','measured':True,'at_s':100.,'question_id':'q'}]}
    measured=azure_trace(base,{'offsets':[4.,176.],'first_row':100},'long')['events']
    assert measured[0]==base['events'][0]
    assert measured[1]['at_s']==49. and measured[1]['lengths']=={'1024':[24]}
    assert measured[2]['at_s']==221. and measured[2]['phase']=='interval-4'
    assert base['events'][2]['at_s']==100.


def test_nested_controller_share_preserves_demand_and_targets():
    base={'seed':71,'duration_s':200.,'warmup_s':45.,'events':[]}
    for i,n in enumerate((325,112,325,112)):
        phase=f'interval-{i+1}'
        for j in range(n):
            base['events'].append(dict(id=f'b-{i}-{j}',phase=phase,stream='background',measured=True,
                         at_s=45+50*(i+j/n),lengths={'1024':[1000]}))
        for j in range(12):
            base['events'].append(dict(id=f't-{i}-{j}',phase=phase,stream='target',measured=True,at_s=45+50*(i+j/12)))
    traces=routing_traces(base,[f'q-{i}' for i in range(400)],700.)
    def subset(t,stream):
        return {e['id']:(e['at_s'],e.get('question_id')) for e in t['events'] if e['stream']==stream}
    small,large=traces[10],traces[20]
    assert subset(small,'target').items()<=subset(large,'target').items()
    assert subset(large,'background').items()<=subset(small,'background').items()
    for trace in traces.values():assert trace['target_count']%3==0
    for a,b in zip(small['planned_quarters'],large['planned_quarters']):
        assert abs(a['predicted_total_tokens']/b['predicted_total_tokens']-1)<.01
