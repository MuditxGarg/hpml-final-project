from itertools import product

import numpy as np
import pytest

import block_resolution as study


def paired_cells():
    cells = {}
    for i in range(6):
        cells[i, 'adaptive'] = (8, 100)
        cells[i, 'a'] = (10 if i < 3 else 4, 100)
        cells[i, 'b'] = (4 if i < 3 else 10, 100)
    return cells


def test_all_ordered_samples_and_reselection():
    cells = paired_cells()
    report = study.exact_comparison(cells, ['a', 'b'])
    direct = []
    for draw in product(range(6), repeat=6):
        n = sum(i < 3 for i in draw)
        direct.append((48 - max(24 + 6*n, 60 - 6*n)) / 600)
    assert report['difference'] == pytest.approx(.01)
    assert report['exact_lower95'] == pytest.approx(np.quantile(direct, .05))
    assert report['nonpositive'] == pytest.approx(np.mean(np.array(direct) <= 0))
    assert report['best_frequency'] == pytest.approx(dict(a=.5, b=.5))
    assert report['time_effect'] == 0
    assert report['timing_radius_s'] == pytest.approx(100 / 15)


def test_pressure_signal_omission_and_timing_alone():
    choices = study.limits()
    assert choices['ordered'] == 46656 and choices['multiplicities'] == 462
    assert choices['omitted'][1]['exact'] == pytest.approx((5/6)**6)
    assert [r['wins'] for r in choices['patterns'] if not r['losses'] and r['positive']] == [3, 4, 5, 6]
    assert all(r['seeded_min'] > .05 for r in choices['omitted'][:3])
    assert all(r['seeded_max'] < .05 for r in choices['omitted'][3:])
    cells = {(i, a): (6, 100 if a == 'a' else 99) for i in range(6) for a in ('adaptive', 'a')}
    report = study.exact_comparison(cells, ['a'])
    assert report['timing_radius_s'] == pytest.approx(.5)
    assert report['count_effect'] == 0
    assert report['time_effect'] == pytest.approx(report['difference'])
    assert report['equal_time_nonpositive'] == 1 and report['nonpositive'] == 0
    assert report['equal_time_lower95'] == 0 and report['exact_lower95'] > 0


def test_decomposition_and_competitor_change_under_timing_perturbation():
    cells = {(b, arm): pair for b in range(6) for arm, pair in
             [('a', (8, 100)), ('b', (2, 26)), ('adaptive', (10, 101))]}
    report = study.exact_comparison(cells, ['a', 'b'])
    assert report['best'] == 'a'
    assert report['timing_radius_s'] == pytest.approx((10*26-2*101)/12)
    assert report['count_effect'] + report['time_effect'] == pytest.approx(report['difference'])
    cells[1, 'a'] = 8, 0
    with pytest.raises(ValueError, match='duration'):
        study.exact_comparison(cells, ['a', 'b'])
    with pytest.raises(ValueError, match='duplicate'):
        study.exact_comparison(cells, ['adaptive'])


def test_live_read_only_check_uses_verified_cells(monkeypatch):
    data = paired_cells()
    choices = {'fixed-1-0': 'a', 'selected-light': 'a', 'selected-busy': 'b', 'adaptive': 'adaptive'}
    audit = dict(registered_pass=False, measured_both=True, code='p', cell_journal='j',
                 blocks=dict(sensitive=2, earlier_vs_light=1, continued_vs_busy=1),
                 paired={k: dict(difference=.01, lower95=0.) for k in ('fixed', 'all_controls', 'constant_pressure')})
    plan = dict(fixed_widths=[1], fixed_budgets=[0], other_controls=['selected-light', 'selected-busy'])
    monkeypatch.setattr(study.pressure, 'live', lambda folder: audit)
    monkeypatch.setattr(study.pressure, 'locked_inputs', lambda: (None, plan, None, None))

    def read(path):
        _, b, arm = path.stem.split('-', 2)
        count, seconds = data[int(b), choices[arm]]
        return dict(correct_on_time=count, gpu_seconds=seconds)

    monkeypatch.setattr(study.pressure, 'read', read)
    report = study.live(study.Path('synthetic'))
    assert report['pressure_sensitive_blocks'] == 2
    assert report['comparisons']['all_controls']['nonpositive'] > .05
    assert not report['registered_pass']
    audit['paired']['fixed']['difference'] = .2
    with pytest.raises(ValueError, match='changed'):
        study.live(study.Path('synthetic'))
