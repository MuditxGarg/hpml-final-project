import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('study',Path(__file__).with_name('known_load_switch.py'))
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def test_assignments_match_quota_and_reverse_phase():
    ids=[str(i) for i in range(60)]
    for reverse in (False,True):
        known=m.assignments(ids,42,'known-load',reverse)
        blind=m.assignments(ids,42,'matched-random',reverse)
        assert sum(v==2048 for v in known.values())==30
        assert sum(v==2048 for v in blind.values())==30
        assert known['0']==(0 if reverse else 2048)
        assert blind==m.assignments(ids,42,'matched-random',not reverse)

def test_background_failure_is_infinite():
    rows=[dict(stream='background',measured=True,status='completed',latency_s=1.,phase='p1')]*18
    rows += [dict(stream='background',measured=True,status='timeout',phase='p1')]*2
    assert m.background_summary(rows)['phases']['p1']['p95_s']==float('inf')
    assert not m.background_summary(rows)['all_pass']

def test_no_background_is_not_feasible():
    assert not m.background_summary([])['all_pass']

def test_trace_actions_correspond_to_original_offer_phase():
    q=[dict(id=str(i),thinking='t',nothinking='n') for i in range(60)]
    for reverse in (False,True):
        trace=m.build_trace(q,[dict(thinking='t',nothinking='n')],42,1,2,reverse)
        targets=[r for r in trace['events'] if r['stream']=='target']
        a=m.assignments([r['question_id'] for r in targets],42,'known-load',reverse)
        assert len(targets)==60
        assert all((a[r['question_id']]==2048)==(r['phase_rate']=='light') for r in targets)
        assert trace==m.build_trace(q,[dict(thinking='t',nothinking='n')],42,1,2,reverse)
        assert all(r['at_s']>=20 for r in targets)
