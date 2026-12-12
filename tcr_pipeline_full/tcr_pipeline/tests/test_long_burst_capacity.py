from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
from burst_timing_control import even_trace
from long_burst_capacity import PEAK, RATES, SEEDS, TOTAL, reference_counts
from report_long_burst_capacity import compare_shared, rolling_peak, summarize


def test_even_arrivals_preserve_tied_offer_order_and_warmup():
    schedule = [dict(phase='warmup',start_s=0,end_s=45),
                dict(phase='interval-1',start_s=45,end_s=95),
                dict(phase='interval-2',start_s=95,end_s=145)]
    events = [dict(id='w',measured=False,phase='warmup',at_s=3),
              dict(id='a',measured=True,phase='interval-1',at_s=46),
              dict(id='b',measured=True,phase='interval-1',at_s=46),
              dict(id='c',measured=True,phase='interval-2',at_s=144)]
    updated = even_trace(dict(schedule=schedule,events=events))['events']
    assert [x['id'] for x in updated] == ['w','a','b','c']
    assert [x['at_s'] for x in updated] == [3,57.5,82.5,120]
    assert events[1]['at_s'] == 46


def test_recorded_window_preserves_reference_peaks_and_totals():
    native = [271, 312, 223, 311, 359, 504, 393, 330, 379, 314, 355, 345]
    ref = reference_counts(native)
    for rate in RATES:
        assert len(ref[rate]) == 12 and sum(ref[rate]) == TOTAL[rate]
        assert max(ref[rate]) == ref[rate][5] == PEAK[rate]
    assert all(a <= b for a,b in zip(ref['r700'],ref['r712']))
    assert rolling_peak([0, 0, 10, 11],10) == .2
    assert rolling_peak([1, 1, 2, 11],10) == .3


def test_paired_target_outcomes_only_count_shared_offers_once():
    def event(rate, name, timely, time='46'):
        return dict(lane='pair-1',load=rate,event=name,stream='target',question=name,
                    useful=str(timely),offered_at_s=time)
    events = [event('r700','A',True),event('r700','B',False),
              event('r712','A',False),event('r712','B',True),event('r712','C',True)]
    target = compare_shared(events,'pair-1')[1]
    assert target['gained'] == target['lost'] == target['timely_higher_only'] == 1
    assert target['shared'] == 2
    events[2]['offered_at_s'] = '48'
    with pytest.raises(ValueError,match='Shared offer'):
        compare_shared(events,'pair-1')


def test_failure_in_last_recorded_interval_prevents_promotion():
    qs, cells, offers = [], [], []
    for seed in SEEDS:
        common = dict(load='r712',seed=str(seed))
        fail_panel = seed == SEEDS[-1]
        cells.append(dict(**common,background_offers='12',timely_background=str(12-int(fail_panel)),
                          target_offers='0',timely='0',correct='0',transport_failures=str(int(fail_panel)),
                          dropped='0',target_tokens='0',bg_tokens='24',wall_s='650'))
        for i in range(1,13):
            missed = fail_panel and i==12
            phase = f'interval-{i}'
            qs.append(dict(**common,phase=phase,period='recorded',meets_loose=str(not missed),
                           unconditional_p95_s='' if missed else '15.0'))
            offers.append(dict(**common,phase=phase,stream='background',status='timeout' if missed else 'completed',
                               offered_at_s='50',finished_at_s='' if missed else '65'))
    result = summarize('r712',qs,cells,offers,[],24.75)
    assert result['passed'] == 47 and result['intervals'] == 48
    assert result['worst_p95_s'] is None and result['margin_s'] is None
    with pytest.raises(ValueError,match='Incomplete'):
        summarize('r712',qs[:-1],cells,offers,[],24.75)
