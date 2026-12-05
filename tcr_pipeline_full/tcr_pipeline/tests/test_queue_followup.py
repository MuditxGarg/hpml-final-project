from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'cluster'))
from analyze_queue_background import compare
from analyze_queue_outcomes import power_integral
from pressure_followup import pending_panels


def test_time_limited_continuation_cannot_repeat_a_measured_cell(tmp_path):
    protocol = {'primary_seeds': [1, 2, 3]}
    state = {'status': 'partial_deadline', 'completed_seeds': [1, 2], 'skipped_seeds': [3]}
    assert pending_panels(protocol, state, tmp_path) == [3]
    block = tmp_path / 'seed-3/seed-3-recorded'
    block.mkdir(parents=True)
    (block/'cell-0-N0-B0.jsonl').touch()
    with pytest.raises(ValueError, match='already contains measured'):
        pending_panels(protocol, state, tmp_path)


def test_energy_interpolates_edges_and_rejects_a_telemetry_gap():
    def device(values):
        return [dict(at_s=t, gpu={'power.draw': watts}) for t,watts in values]
    power = device([(0, 40), (1, 60), (2, 80), (3, 100)])
    value, reason = power_integral(power, .4, 2.6)
    assert value == pytest.approx(154) and reason is None
    assert power_integral(device([(0, 40), (4, 40)]), 0, 4)[0] is None


def test_background_p95_is_withheld_if_a_paired_quarter_is_unbounded():
    phases = ('interval-1', 'interval-3')
    rows = {(seed, arm, phase): dict(jobs='100', within_loose='90' if arm=='A' else '95',
            meets_loose=str(arm=='B'), unconditional_p95_s='20' if arm=='A' else '15')
            for seed in (1,2) for arm in ('A','B') for phase in phases}
    rows[1,'A','interval-1']['unconditional_p95_s'] = ''
    result = compare(rows, [1,2], ('A','B'), phases)
    assert result['mean_quarter_p95_gap_s'] is None
    assert result['missing_paired_tails'] == 1
    assert result['joint_outcomes'] == {'only second passes': 4}
    assert result['timely_background_gap']['ci95'] == pytest.approx([-.05, -.05])
