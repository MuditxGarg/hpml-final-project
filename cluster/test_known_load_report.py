import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('report',Path(__file__).with_name('report_known_load_switch.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_target_deadlines_and_control_exclusion():
    rows=[dict(stream='target',measured=True,question_id='q',status='completed',pred='x',latency_s=88,completion_tokens=12),
          dict(stream='target',measured=True,question_id='r',status='timeout'),
          dict(stream='target',measured=True,question_id='s',status='not_offered_control')]
    targets,metrics=m.score(rows,{'q':'x','r':'y'},100,lambda g,p:g==p)
    assert metrics['target_offers']==2 and metrics['correct']==1 and metrics['correct_87s']==0
    assert metrics['output_tokens']==12
    assert targets[1]['correct'] is False

def test_goodput_uses_whole_elapsed_time_and_timely_background():
    rows=[dict(stream='background',measured=True,status='completed',latency_s=29,completion_tokens=512),
          dict(stream='target',measured=True,question_id='q',status='completed',pred='x',latency_s=80,completion_tokens=10)]
    _,metrics=m.score(rows,{'q':'x'},200,lambda g,p:g==p)
    assert metrics['timely_deliveries_per_cell_s']==.01
