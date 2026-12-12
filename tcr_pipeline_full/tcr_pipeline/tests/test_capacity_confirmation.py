from datetime import datetime
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
from capacity_diagnostics import iterations, progress, timing_window, validate_host
from report_capacity_confirmation import aggregate
from report_rate_refinement import condition


def test_stall_detection_requires_an_active_engine_and_continuous_samples():
    def sample(t, running, generated):
        return {'at_s': t, 'metrics': {'vllm:generation_tokens_total': generated,
                                       'vllm:num_requests_running': running}}
    rows = [sample(t, 3, 400) for t in range(45,57)]
    gpu = [{'at_s': 52, 'gpu': {'utilization.gpu': 0}}]
    observed = progress(rows, gpu, 45, 58)
    assert observed['longest_flat_s']==11 and observed['observed_recurrence']
    assert observed['flat_gpu_median_pct']==0 and observed['min_running']==3
    missing = progress(rows[:3]+rows[8:], gpu, 45, 58)
    assert missing['gaps_over_2_5s']==1 and not missing['observed_recurrence']
    rows[5]=sample(50,0,400)
    assert not progress(rows,gpu,45,58)['observed_recurrence']


def test_engine_duration_and_logged_second_share_the_host_time_origin(tmp_path):
    start = datetime(2026,12,5,10,0).timestamp()
    clock = dict(pids=dict(EngineCore=10,APIServer=11,client=12), clock_ticks_per_s=100,
                 wall_ns=round(start*1e9), monotonic_ns=110_000_000_000, monitor_start_monotonic_s=110.)
    log = tmp_path/'server.log'
    log.write_text('(APIServer pid=11) INFO 12-05 10:00:03 [loggers.py:90] '
                   'Engine 000: Iteration(31): 2 context requests, iteration elapsed time: 7.50 ms, GPU KV cache usage: 2.0%\n')
    steps = iterations(log, clock)
    before = dict(user_ticks=20,system_ticks=3,main_runtime_ns=10,main_runqueue_wait_ns=8,main_slices=12)
    after = dict(user_ticks=25,system_ticks=4,main_runtime_ns=50,main_runqueue_wait_ns=18,main_slices=16)
    host = [dict(at_s=t,processes={p:c for p in clock['pids']}) for t,c in [(0,before),(3,before),(5,after),(8,after)]]
    validate_host(host,steps,clock,2,7)
    assert steps==[dict(iteration=31,api_log_second_s=3.,elapsed_ms=7.5)]
    full=timing_window(host,steps,clock,2,5)
    assert full['iteration_max_ms']==7.5 and full['EngineCore_cpu_s']==pytest.approx(.06)
    assert full['EngineCore_main_runqueue_wait_s']==pytest.approx(1e-8)
    assert timing_window(host,steps,clock,0,3.5)['native_iterations']==0
    with pytest.raises(ValueError,match='Duplicate'):
        validate_host(host,steps+steps,clock,2,7)


def test_one_failed_interval_on_a_fresh_panel_prevents_confirmation():
    cells, quarters, historical = [], [], []
    for rate,share in [('r700',10),('r700',20),('r725',10)]:
        historical.append(dict(load=rate,share=share,passed=16,quarters=16))
        for seed in range(4):
            lane=f'fresh-{seed+1}'
            base=dict(lane=lane,seed=seed,load=rate,share=share)
            cells.append(dict(**base,wall_s=10,background_offers=12,timely_background=8,target_offers=3,
                              correct=2,timely=2,transport_failures=0,dropped=0))
            for q in range(4):
                failed = rate=='r725' and seed==0 and q==1
                quarters.append(dict(**base,phase=f'interval-{q+1}',meets_loose=str(not failed),
                                     unconditional_p95_s='26' if failed else '22'))
    result=aggregate(cells,quarters,historical,24.75)
    assert [c['confirmed'] for c in result]==[True,True,False]
    assert result[-1]['fresh_passes']==15 and result[-1]['margin_s']==-1.25
    assert result[-1]['timely_per_s']==1
    with pytest.raises(ValueError,match='Incomplete'):
        aggregate(cells,quarters[:-1],historical,24.75)


def test_midpoint_preserves_an_infinite_failure_tail_and_requires_four_pairs():
    panel = dict(load='r712', panels=1, passed=4, quarters=4, max_p95_s=23.0,
                 timely=25, target_offers=30, timely_background=270, background_offers=275,
                 transport_failures=0, dropped=0, wall_s=100)
    panels = [panel.copy() for _ in range(4)]
    measured = condition('r712', panels, 24.75)
    assert measured['passed'] == 16 and measured['margin_s'] == 1.75
    assert measured['timely_per_s'] == 2.95
    panels[2].update(passed=3, max_p95_s=None, transport_failures=4)
    failed = condition('r712', panels, 24.75)
    assert failed['passed'] == 15 and failed['worst_p95_s'] is None and failed['margin_s'] is None
    with pytest.raises(ValueError, match='Incomplete'):
        condition('r712', panels[:3], 24.75)
