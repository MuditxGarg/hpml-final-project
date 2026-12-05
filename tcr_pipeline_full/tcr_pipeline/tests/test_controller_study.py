"""Protocol, failure accounting and deadline regressions for the bounded study."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'cluster'))
import controller_study as study
import controller_watchdog as watchdog
import controller_report as report
from load_policy import Threshold
from matched_real_answers import schedule_phases, select_questions


def test_cohort_excludes_pilot_and_is_reproducible():
    prompts = [dict(id=f'{level}-{i:03}', thinking='t', nothinking='n') for level in range(1, 6) for i in range(100)]
    labels = {p['id']: dict(level=int(p['id'][0])) for p in prompts}
    excluded = {f'{level}-{i:03}' for level in range(1, 6) for i in range(10)}
    chosen = study.cohort_rows(prompts, labels, excluded, select_questions)
    assert len(chosen) == len({q['id'] for q in chosen}) == 75
    assert not excluded & {q['id'] for q in chosen}
    assert all(sum(q['level'] == level for q in chosen) == 15 for level in range(1, 6))
    assert chosen == study.cohort_rows(list(reversed(prompts)), labels, excluded, select_questions)


def test_controller_intervention_only_removes_width():
    original = [dict(kind='threshold', name='kv-ladder', fallback='1:0',
                     rules=[dict(action='1:2048', kv_below=.5), dict(action='4:0', kv_below=.8)])]
    specs = study.policies(original)
    assert specs[0] == original[0]
    old, new = Threshold(specs[0]), Threshold(specs[1])
    for kv, expected_old, expected_new in [(0, (1, 2048), (1, 2048)), (.5, (4, 0), (1, 0)),
                                            (.79, (4, 0), (1, 0)), (.8, (1, 0), (1, 0))]:
        signal = dict(kv=kv, age_s=5)
        assert old.choose(signal, 1, 'q')[0] == expected_old
        assert new.choose(signal, 1, 'q')[0] == expected_new
    for signal in [None, dict(kv=0, age_s=5.001)]:
        assert new.choose(signal, 1, 'q')[0] == old.choose(signal, 1, 'q')[0] == (1, 0)
    assert specs[2]['shares'] == {'1:0': .3, '1:2048': .7}


def test_square_has_exactly_eight_equal_measurement_phases():
    window = 75 / (.05 * 3.4664797065720796)
    phases = schedule_phases('square', dict(light=1.86, contended=3.46), 60, window, window / 8)
    assert len(phases) == 9
    assert [p['rate_label'] for p in phases[1:]] == ['light', 'contended'] * 4
    assert all(p['end_s'] - p['start_s'] == pytest.approx(window / 8) for p in phases[1:])


def test_block_requires_margin_and_observed_slowdown():
    required = study.block_seconds(400)
    assert required == pytest.approx(8 * (400 + study.PILOT_CELL_OVERHEAD_S) * 1.25 + 120)
    assert study.can_start_block(100, 100 + required, 400)
    assert not study.can_start_block(100.01, 100 + required, 400)
    assert not study.can_start_block(100, 100 + required, 400, [600])
    assert study.block_seconds(400, [420]) == required
    assert study.block_seconds(400, [600], cell_count=5) == pytest.approx(5 * 600 * 1.25 + 120)


def test_explicit_calibration_ladder_is_opt_in_and_frozen():
    assert study.calibration_options({}) == []
    assert study.calibration_options({'calibration_ladder': {'rates_rps': [1.5, 4], 'diagnose_anchor': True}}) == [
        '--rates', '1.5', '4', '--diagnose-anchor']
    for rates in ([4, 2], [], [1, float('nan')], [0, 2]):
        with pytest.raises(ValueError):
            study.calibration_options({'calibration_ladder': {'rates_rps': rates}})


def test_gpu_budget_rounds_down_and_includes_failed_attempts():
    settings = dict(gpu_budget_seconds=18000, gpu_cutoff_epoch=100000)
    assert watchdog.allocation_seconds(settings, 1000, 61) == 17880
    assert watchdog.allocation_seconds(settings, 99939, 0) == 60
    assert watchdog.allocation_seconds(settings, 100001, 0) == 0
    assert watchdog.allocation_seconds(settings, 1000, 18001) == 0


@pytest.mark.parametrize(('value', 'seconds'), [('2:15:00', 8100), ('4:03', 243), ('1-02:03:04', 93784), ('0:00', 0)])
def test_actual_slurm_grant_is_parsed(value, seconds):
    assert study.slurm_seconds(value + '\n') == seconds


@pytest.mark.parametrize('value', ['', 'INVALID', 'UNLIMITED', '4:00:00\n3:00:00'])
def test_unknown_slurm_grant_fails_closed(value):
    with pytest.raises(ValueError, match='actual Slurm time'):
        study.slurm_seconds(value)


def test_watchdog_cancels_pending_at_queue_cutoff_and_running_at_gpu_cutoff():
    settings = dict(queue_cutoff_epoch=200, gpu_cutoff_epoch=500, gpu_budget_seconds=1000)
    assert watchdog.cancellation_reason(settings, 200, 'PENDING', 0) == 'queue cutoff reached'
    assert watchdog.cancellation_reason(settings, 200, 'RUNNING', 50) is None
    assert watchdog.cancellation_reason(settings, 455, 'RUNNING', 50).startswith('absolute GPU cutoff')
    assert watchdog.cancellation_reason(settings, 100, 'RUNNING', 500, 455).startswith('cumulative GPU budget')
    assert watchdog.cancellation_reason(settings, 1000, 'COMPLETED', 1000) is None


def test_retry_forbidden_after_comparison_or_unsuccessful_rate_selection(tmp_path):
    item = dict(output=str(tmp_path), accounting=dict(state='FAILED'))
    study.write(tmp_path / 'execution.json', dict(status='failed', comparison_started=False))
    assert watchdog.retry_allowed([item], 2)
    study.write(tmp_path / 'execution.json', dict(status='failed', comparison_started=True))
    assert not watchdog.retry_allowed([item], 2)
    study.write(tmp_path / 'execution.json', dict(status='failed', comparison_started=False))
    (tmp_path / 'calibration').mkdir()
    study.write(tmp_path / 'calibration/calibration.json', dict(status='no contended rung satisfies the rule; extend or refine the ladder'))
    assert not watchdog.retry_allowed([item], 2)
    assert not watchdog.retry_allowed([item, item], 2)


def test_phase_failure_denominator_cannot_hide_failed_tail():
    records = [dict(status='completed', latency_s=1.) for _ in range(18)]
    records += [dict(status='error', latency_s=None) for _ in range(2)]
    result = report.phase_background(records, 5.)
    assert result['completed_p95_s'] == 1.
    assert result['incomplete_p95_tail']
    assert not result['meets_loose']
    assert not report.phase_background([], 5.)['meets_loose']


def test_paired_difference_reverses_interval_as_well_as_point():
    summary = dict(paired_differences=[dict(action=[1, 0], minus='two-action-kv', metric='efficiency',
                                            value=2, ci95=[1, 4], questions=75)])
    assert report.gap(summary, 'two-action-kv', '1:0', 'efficiency') == dict(value=-2, ci95=[-4, -1], questions=75)


def test_bundle_tampering_rejected(tmp_path):
    (tmp_path / 'policies.json').write_text('[]')
    study.write(tmp_path / 'SHA256.json', {'policies.json': study.sha(tmp_path / 'policies.json')})
    study.verify_bundle(tmp_path)
    (tmp_path / 'policies.json').write_text('[1]')
    with pytest.raises(ValueError, match='checksum mismatch'):
        study.verify_bundle(tmp_path)


def test_watchdog_records_and_cancels_only_its_submitted_job(tmp_path, monkeypatch):
    settings = dict(root=str(tmp_path), bundle=str(tmp_path / 'bundle'), repo=str(tmp_path), assets=str(tmp_path),
                    started_epoch=1, queue_cutoff_epoch=200, gpu_cutoff_epoch=5000,
                    gpu_budget_seconds=18000, max_attempts=2)
    path = tmp_path / 'study.json'
    study.write(path, settings)
    clock = {'now': 100, 'cancelled': False}
    calls = []

    def fake_command(args):
        args = [str(a) for a in args]
        calls.append(args)
        if args[0] == 'sbatch':
            clock['now'] = 300
            return '333'
        if args[0] == 'squeue':
            assert args[3] == '333'
            return '' if clock['cancelled'] else 'PENDING|0:00|Priority'
        if args[0] == 'sacct':
            state = 'CANCELLED' if clock['cancelled'] else 'PENDING'
            return f'333|{state}|0|Unknown|Unknown||0:0'
        if args[0] == 'scancel':
            assert args == ['scancel', '333']
            clock['cancelled'] = True
            return ''
        raise AssertionError(args)

    monkeypatch.setattr(watchdog, 'command', fake_command)
    monkeypatch.setattr(watchdog, 'verify_bundle', lambda _: None)
    monkeypatch.setattr(watchdog.time, 'time', lambda: clock['now'])
    monkeypatch.setattr(watchdog.time, 'sleep', lambda _: None)
    monkeypatch.setattr(watchdog.subprocess, 'call', lambda *a, **k: 0)
    monkeypatch.setattr(sys, 'argv', ['watchdog', '--study', str(path)])
    watchdog.main()
    state = study.read(tmp_path / 'watchdog.json')
    assert state['status'] == 'complete'
    assert state['attempts'][0]['cancel_reason'] == 'queue cutoff reached'
    assert [args for args in calls if args[0] == 'scancel'] == [['scancel', '333']]
