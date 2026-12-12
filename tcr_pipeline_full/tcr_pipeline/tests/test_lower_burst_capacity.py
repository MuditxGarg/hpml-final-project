from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'cluster'))
from lower_burst_capacity import PEAK, RATES, TOTAL, lower_reference, rank_subset, remap
from report_lower_burst_capacity import eligible_rates
from verify_lower_burst_inputs import measured, payload


def test_thinning_keeps_tied_events_and_exact_reference_counts():
    items = [(i // 3, i) for i in range(30)]
    high = rank_subset(items, 24)
    low = rank_subset(high, 19)
    assert len(low) == 19 and set(low) < set(high) < set(items)
    assert low == sorted(low)
    assert rank_subset(items, 30) == items and rank_subset(items, 0) == []
    with pytest.raises(ValueError):
        rank_subset(items, 31)
    parent = [190, 205, 135, 250, 195, 350, 270, 200, 280, 180, 290, 281]
    for rate in RATES:
        bins = lower_reference(parent, rate)
        assert sum(bins) == TOTAL[rate] and bins[5] == max(bins) == PEAK[rate]
    assert all(a <= b for a, b in zip(lower_reference(parent, 'r600'), lower_reference(parent, 'r650')))


def test_new_clock_keeps_order_payloads_warmup_and_shared_times():
    bins = [271, 312, 223, 311, 359, 504, 393, 330, 379, 314, 355, 345]
    ticks = [50 * i + 5 for i, n in enumerate(bins) for _ in range(n)]
    info = dict(first_row=15_000, first_timestamp=0, source_span_s=600)
    warmup = dict(measured=False, id='warm', at_s=0)
    events = []
    for i in range(60):
        e = dict(id=f'original-{i}', source_row=i, measured=True, at_s=46+i, phase='interval-1')
        if i % 3:
            e.update(stream='background', prompt_index=i, lengths={'1024': [1_000+i]})
        else:
            e.update(stream='target', question_id=f'q-{i}')
        events.append(e)
    traces = {'r650': dict(warmup_s=45, events=[warmup, *events]),
              'r600': dict(warmup_s=45, events=[warmup, *events[::2]])}
    out, rows = remap(traces, info, ticks, 700)
    for rate in RATES:
        new = measured(out[rate])
        assert [payload(e) for e in new] == [payload(e) for e in measured(traces[rate])]
        assert out[rate]['events'][0] == warmup and all(e['source_row'] >= 15_000 for e in new)
        assert all(e['at_s'] == rows[e['source_row']-15_000]['offer_s'] for e in new)
    assert measured(out['r600']) == measured(out['r650'])[::2]
    assert measured(traces['r650'])[0]['source_row'] == 0


def test_advancement_requires_every_interval_in_each_original_repetition():
    results = [dict(family='original', load=r, repetition=k, passed=48, intervals=48)
               for r in RATES for k in (1, 2)]
    assert eligible_rates(results) == list(RATES)
    results[-1]['passed'] = 47
    assert eligible_rates(results) == ['r600']
    results[0]['passed'] = 47
    assert eligible_rates(results) == []
    with pytest.raises(ValueError):
        eligible_rates(results[:-1])
    results[-1]['intervals'] = 47
    with pytest.raises(ValueError):
        eligible_rates(results)
