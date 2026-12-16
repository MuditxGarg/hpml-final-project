from collections import Counter
from itertools import permutations

import numpy as np
import pytest

import allocation_controls as study


def test_uniform_subsets_random_tie_breaking_matches_ordered_enumeration():
    answers = [dict(key=k, ok=ok) for k, ok in [('a', 1), ('a', 1), ('b', 0), ('b', 0), ('c', 1), (None, 0)]]
    prob = study.votes(answers)
    for width in range(1, len(answers) + 1):
        scores = []
        for draw in permutations(answers, width):
            counts = Counter(a['key'] for a in draw if a['key'])
            if counts:
                key = max(counts, key=counts.get)
                scores.append(next(a['ok'] for a in draw if a['key'] == key))
            else:
                scores.append(0.)
        assert prob[width] == pytest.approx(np.mean(scores))
    assert study.votes([dict(key='', ok=False)] * 16) == [0.] * 17


def test_fixed_mixture_recomputed_under_changing_order_of_costs():
    fixed = np.array([[[.4, 100], [.5, 200], [.8, 300]],
                      [[.9, 400], [.6, 300], [.5, 100]],
                      [[.3, 100], [.7, 100], [.6, 200]]])
    assert study.frontier(fixed, np.array([200, 250, 200])).tolist() == pytest.approx([.6, .7, .7])
    with pytest.raises(ValueError, match='cheapest'):
        study.frontier(fixed, np.array([200, 50, 200]))


def test_interpolated_direct_caps_charge_the_truncated_prefix():
    samples = np.array([[[1, 2], [1, 4], [0, 6], [0, 6]]])
    # Caps of 3 and 4 cost 2.75 and 3.50 on average. Only the latter recovers answer two.
    r = study.cap_match(samples, 3.125)
    assert r['lower_cap'] == 3 and r['upper_cap'] == 4
    assert r['upper_share'] == .5 and r['accuracy'] == .375


def test_matched_abstentions_keep_all_offers_in_denominator():
    raw = np.zeros((10, 16, 5, 2), dtype=int)
    raw[:, :, 0] = [1, 500]
    raw[:, :, 1] = [0, 250]
    choices = np.array([0, 1] * 5)
    info = study.short_controls(raw, choices, draws=50)
    assert info['routed']['accuracy']['value'] == pytest.approx(.5)
    assert info['matched']['accuracy']['value'] == pytest.approx(.75)
    assert info['routed']['mean_tokens']['value'] == pytest.approx(info['matched']['mean_tokens']['value'])
    assert info['short_answer_gain']['value'] == pytest.approx(-.25)
    assert info['allocation_gain']['value'] == pytest.approx(0)
    assert info['cap_on_short']['overall_cost'] == pytest.approx(375)


def test_calibration_whole_ties_and_default():
    labels = np.zeros((5, 5, 2))
    labels[:, 0, 1] = 40
    labels[:, -1, 1] = 100
    score = np.array([5, 4, 3, 3, 2])
    assert study.threshold(score, labels) == 2.5
    labels[:, 0, 1] = 80
    assert study.threshold(score, labels) is None


def test_outer_costs_and_grades_never_set_thresholds_or_routes():
    rng = np.random.default_rng(876)
    x = rng.normal(size=(40, 6))
    labels = np.stack((rng.random((40, 5)), rng.uniform(250, 600, (40, 5))), axis=2)
    labels[:, -1, 1] += 1000
    train, test = np.arange(30), np.arange(30, 40)
    base = study.fit(x, labels, train, test, 4)
    labels[test] = -1e6
    changed = study.fit(x, labels, train, test, 4)
    for mode in study.MODES:
        assert base[1][mode] == changed[1][mode]
        np.testing.assert_array_equal(base[0][mode], changed[0][mode])
        np.testing.assert_array_equal(base[2][mode], changed[2][mode])
    with pytest.raises(ValueError, match='overlap'):
        study.fit(x, labels, train, train, 4)
