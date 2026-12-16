import pytest

import deadline_sensitivity as study


def cell(*latencies, wall=100):
    return study.Measured(wall, tuple(latencies))


def test_ties_censoring_and_eventual_jobs():
    data = cell(1, 2, 2, 4, 8, 9)
    assert data.hits(2) == 3
    assert data.area(2, 8) == pytest.approx(3 + 4/6)
    joined = study.join(data, cell(1, 5, wall=55))
    assert joined.wall == 155 and joined.hits(2) == 4
    assert joined.correct_latencies == (1, 1, 2, 2, 4, 5, 8, 9)


def test_nonmonotone_winning_ranges_and_oracle():
    row = {'1:0': cell(1), '4:0': cell(3, 3, 3, 5), '1:2048': cell(), 'adaptive': cell(2, 2, 4, 4)}
    stats, ranges = study.curve({1: row, 2: row}, 'adaptive', 1, 5)
    assert ranges['intervals'] == [[2, 3], [4, 5]]
    assert stats['win_fraction'] == stats['all_seed_fraction'] == .5
    assert stats['loose_gap'] == 0
    assert stats['mean_rate'] == .02
    assert stats['uniform_gap'] == pytest.approx(.005)
    assert stats['gap_against_envelope'] == pytest.approx(0)
    assert stats['boot_low'] == pytest.approx(.005)


def test_frozen_choice_differs_from_reselecting_after_each_seed_draw():
    base = {'1:2048': cell(), 'adaptive': cell(1, 1, 1)}
    a = dict(base, **{'1:0': cell(1, 1, 1, 1), '4:0': cell()})
    b = dict(base, **{'4:0': cell(1, 1, 1, 1), '1:0': cell()})
    summary, ranges = study.curve({1: a, 2: b}, 'adaptive', 1, 5)
    assert summary['win_fraction'] == 1
    assert summary['all_seed_fraction'] == 0
    assert summary['boot_low'] == pytest.approx(-.01)
    assert summary['boot_high'] == pytest.approx(.01)
    assert ranges['intervals'] == [[1, 5]]
    with pytest.raises(ValueError, match='deadline'):
        study.curve({1: a, 2: b}, 'adaptive', 5, 5)


def test_endpoint_upper_bound_uses_best_fixed_tight_rate():
    rows = {a: dict(tight_rate=.7, whole=.9) for a in study.archived.FIXED}
    rows['adaptive'] = dict(tight_rate=.4, whole=.7)
    bounds = study.endpoints(dict(arm='adaptive'), rows)
    assert bounds['impossible'] and bounds['upper'] == 0 and bounds['lower'] == -.5
