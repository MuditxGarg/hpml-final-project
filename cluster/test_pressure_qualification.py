import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('pq',Path(__file__).with_name('pressure_qualification.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def samples(queued=True,recover=True):
    return [dict(at_s=t,gauges={'vllm:num_requests_waiting':2 if queued and 30<=t<50 or not recover and t>=110 else 0}) for t in range(120)]

def rows(latency=5):
    return [dict(stream='background',measured=True,phase=phase,status='completed',latency_s=latency) for phase in ('pressure','recovery') for _ in range(30)]

def test_requires_measured_queue_not_rate_label():
    assert not m.assess(samples(False),rows())['qualified']
    assert m.assess(samples(),rows())['qualified']

def test_rejects_infeasible_or_unrecovered_or_missing_telemetry():
    assert not m.assess(samples(),rows(31))['qualified']
    assert not m.assess(samples(recover=False),rows())['qualified']
    assert not m.assess(samples()[::4],rows())['qualified']

def test_sparse_positive_samples_are_not_sustained_wait():
    s=samples(False)
    for r in s:
        if 20<=r['at_s']<70 and r['at_s']%2==0:r['gauges']['vllm:num_requests_waiting']=1
    assert not m.assess(s,rows())['qualified']
