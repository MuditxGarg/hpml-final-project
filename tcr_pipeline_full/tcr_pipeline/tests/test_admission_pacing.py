from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
from admission_pacing import block_order, release_times
from matched_serving import run_cell


def offer(at, cost=8, measured=True, stream='background'):
    return dict(at_s=at, stream=stream, measured=measured, lengths={'1024':[cost]})


def test_fifo_credit_carries_across_boundaries_and_uses_only_prior_offers():
    events = [offer(.5, measured=False), offer(1), offer(1, stream='target'), offer(1.1),
              offer(1.2), offer(6), offer(6, stream='target')]
    trace = dict(warmup_s=1., events=events)
    releases = release_times(trace, 10, 4.)
    assert releases == pytest.approx([.5, 1, 1.2, 2, 2.8, 6, 6.2])
    assert release_times(trace, None, 4.) == [e['at_s'] for e in events]
    for end in range(len(events)+1):
        assert release_times(dict(trace, events=events[:end]), 10, 4.) == releases[:end]
    with pytest.raises(ValueError, match='fit'):
        release_times(dict(trace, events=[offer(1, 11)]), 10, 4.)


def test_original_offer_sets_latency_and_remaining_http_timeout():
    seen = []
    def runner(row, n, budget, remaining):
        seen.append((row['at_s'], remaining))
        return dict(status='completed')
    trace = dict(events=[offer(0)], warmup_s=0., duration_s=.01)
    row, = run_cell(trace, '', 'm', 1, 0, 1024, timeout_s=1., drain_s=2.,
                    job_runner=runner, admission_offsets=[.04])
    assert seen[0][0] == 0
    assert 0 < seen[0][1] <= .961
    assert row['status'] == 'completed' and row['at_s'] == 0.
    assert row['finished_at_s'] - row['at_s'] == pytest.approx(row['latency_s'])
    assert row['dispatched_at_s'] - row['at_s'] == pytest.approx(row['dispatch_lag_s'])
    assert row['latency_s'] >= row['dispatch_lag_s'] >= .039


@pytest.mark.parametrize('timeout,drain,status', [(.02, .5, 'timeout'), (1., .02, 'censored')])
def test_undispatched_offers_expire_at_original_timeout_or_drain(timeout, drain, status):
    calls = []
    trace = dict(events=[offer(0)], warmup_s=0., duration_s=.01)
    row, = run_cell(trace, '', 'm', 1, 0, 1024, timeout_s=timeout, drain_s=drain,
                    job_runner=lambda *args: calls.append(args), admission_offsets=[5.])
    assert calls == []
    assert row['status'] == status
    assert row['observed_s'] == pytest.approx(min(timeout, trace['duration_s']+drain))
    assert 'dispatched_at_s' not in row


def test_invalid_admission_order_is_rejected_before_sending():
    trace = dict(events=[offer(.2), offer(.3)], warmup_s=0., duration_s=.4)
    for bad in [[.2], [.31,.3], [.1,.3], [.2,float('nan')]]:
        with pytest.raises(ValueError):
            run_cell(trace, '', 'm', 1, 0, 1024, admission_offsets=bad)


def test_all_registered_blocks_have_matched_arms_and_counterbalanced_leads():
    blocks = block_order()
    assert len({(b['seed'],b['load'],b['share']) for b in blocks}) == 16
    for load in ('r750','r798'):
        for share in (10,20):
            group = [b['order'] for b in blocks if b['load']==load and b['share']==share]
            assert all(set(g)=={'immediate','pace6500','pace7250'} for g in group)
            assert {g[0] for g in group} == set(group[0])


def test_audit_detects_a_latency_clock_reset_at_admission():
    from report_admission_pacing import clock_audit
    events = [dict(offer(0),id='first',phase='interval-1'),
              dict(offer(0),id='second',phase='interval-1')]
    trace = dict(events=events,warmup_s=0.)
    raw = [dict(e,status='completed',planned_admission_s=r,dispatched_at_s=r+.01,
                dispatch_lag_s=r+.01,finished_at_s=r+.51,latency_s=r+.51,completion_tokens=8)
           for e,r in zip(events,release_times(trace,10,4.))]
    audited = clock_audit(raw,trace,10,4.)
    assert audited[1]['planned_wait_s']==pytest.approx(.6)
    assert audited[1]['latency_s']==pytest.approx(1.11)
    assert audited[1]['after_dispatch_s']==pytest.approx(.5)
    raw[1]['latency_s']=.50
    with pytest.raises(ValueError,match='original offer'):
        clock_audit(raw,trace,10,4.)


def test_audit_keeps_an_undispatched_failure_in_its_original_interval():
    from controller_report import phase_background
    from report_admission_pacing import clock_audit
    event = dict(offer(10),id='offered',phase='interval-1')
    row = dict(event,status='timeout',planned_admission_s=10.,observed_s=120.)
    timed = clock_audit([row],dict(warmup_s=0.,events=[event]),10,4.)
    summary = phase_background(timed,24.75)
    assert len(timed)==summary['failures']==1
    assert timed[0]['phase']=='interval-1' and timed[0]['after_dispatch_s'] is None
    assert summary['incomplete_p95_tail'] and not summary['meets_loose']
