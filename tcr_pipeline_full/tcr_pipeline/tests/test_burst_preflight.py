from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'cluster'))
import burst_preflight as study


def test_offer_clock_ties_and_carryover_across_boundary():
    schedule = [(85., 'a', 'background', 1), (94., 'b', 'target', 1), (94., 'c', 'background', 1),
                (94., 'd', 'target', 1), (95., 'e', 'background', 2), (96., 'f', 'background', 2)]
    scores = study.arrival_scores(schedule, 1.)
    assert scores[1]['backlog'] == scores[1]['reset'] == 3.
    assert scores[2]['backlog'] == 3.
    assert scores[2]['reset'] == 1.
    assert scores[1]['peak10'] == .4
    assert scores[2]['peak10'] == .5
    assert scores[2]['rate50'] == .04
    assert study.p95(list(range(20))) == 18
    with pytest.raises(ValueError, match='Empty'):
        study.p95([])
    with pytest.raises(ValueError, match='Invalid clock'):
        study.arrival_scores(schedule[::-1], 2.)


def test_excludes_reserved_workloads():
    assert study.cohort(dict(window='old-4', arm='background')) == ('background', 4, 5.)
    with pytest.raises(ValueError, match='Outside'):
        study.cohort(dict(window='new-1', arm='mixed2048'))
    with pytest.raises(ValueError, match='Outside'):
        study.cohort(dict(family='reserved', arm='immediate', share='10'))


def test_calibration_cannot_use_transfer_outcomes_and_ranking_prefers_smaller_rate():
    rows = [dict(panel='original', excerpt=e, p95=11 + x*4, failed=int(x >= 4), reference=6.,
                 scores={d: {m: x for m in study.MODELS} for d in study.DRAINS})
            for x in range(1, 6) for e in range(1, 5)]
    fit = study.calibrate(rows)
    assert fit['drain'] == min(study.DRAINS)
    assert fit['models']['backlog'] == dict(slope=4., intercept=11., conservative=4)
    with pytest.raises(ValueError, match='leakage'):
        study.predict(rows[0], fit)
    probe = dict(rows[0], panel='transfer')
    with pytest.raises(ValueError, match='restricted'):
        study.calibrate([*rows, probe])
    a = study.predict(probe, fit)
    b = study.predict(dict(probe, p95=500, failed=1), fit)
    for k in ('backlog_p95', 'peak10_alert', 'reference_conservative', 'rate50_p95'):
        assert a[k] == b[k]
    negative = [dict(r, p95=50 - r['p95']) for r in rows]
    assert study.fit(negative, 'peak10', 4.)['slope'] == 0


def test_schedules_failing_in_different_intervals_and_different_rates():
    rows = [dict(excerpt=e, reference=r, failed=failed, flag=flag)
            for e, r, failed, flag in [(1, 6., 1, 0), (1, 6., 0, 1), (1, 5., 0, 0), (2, 6., 1, 0)]]
    out = study.alerts(rows, 'flag')
    assert out['intervals'] == dict(tp=0, fn=2, fp=1, tn=1)
    assert out['schedules'] == dict(tp=1, fn=1, fp=0, tn=1)


def test_shared_payload_identity_is_independent_of_source_clock():
    rows = [dict(family='original', excerpt='1', source_row='27', offer_s='46', phase='interval-1'),
            dict(family='fresh', excerpt='1', source_row='99', offer_s='112', event='burst-0000027',
                 phase='interval-2')]
    clocks, locations = study.source_clocks(rows)
    assert clocks['original', 1]['burst-0000027'] == (46, 'interval-1')
    assert clocks['transfer', 1]['burst-0000027'] == (112, 'interval-2')
    assert locations['original', 1].isdisjoint(locations['transfer', 1])
    rows[1]['source_row'] = '27'
    with pytest.raises(ValueError, match='Overlapping'):
        study.source_clocks(rows)
