import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('coord',Path(__file__).with_name('coordinate_deadline_series.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_budget_enforces_one_gpu_three_jobs_and_remaining_cap():
    assert m.can_submit([],0)
    assert m.can_submit([{'elapsed_s':4000},{'elapsed_s':5000}],9000)
    assert not m.can_submit([{}, {}, {}],0)
    assert not m.can_submit([{}],15000)

def test_terminal_state_requires_success():
    assert m.successful({'State':'COMPLETED','ExitCode':'0:0'})
    assert not m.successful({'State':'TIMEOUT','ExitCode':'0:0'})
    assert not m.successful({'State':'COMPLETED','ExitCode':'1:0'})
