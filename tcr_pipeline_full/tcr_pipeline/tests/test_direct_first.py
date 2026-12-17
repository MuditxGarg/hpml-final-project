from itertools import product

import numpy as np
import pytest

import direct_first as study


def test_exact_pairing_and_equality_at_cutoff():
    direct = np.array([[[1, 768], [0, 200], [0, 2048], [1, 1500]]])
    lengths = np.array([[768, 200, 3000, 1500]])
    stop = np.array([[True, True, False, True]])
    full = np.array([[[1, 1000], [0, 1900], [1, 2000]]])
    result = study.estimate(direct, full, lengths, stop, 768)
    visits = []
    for (hit, tokens), (correct, cost) in product(direct[0], full[0]):
        visits.append((hit, tokens) if tokens <= 768 else (correct, 768 + cost))
    np.testing.assert_allclose(result['selected'][0], np.mean(visits, axis=0))
    assert result['restarted'][0] == .5
    assert result['accepted_wins'][0] == pytest.approx(1/12)
    assert result['accepted_losses'][0] == pytest.approx(2/12)
    assert result['interrupted_direct'][0] == .25
    assert result['interrupted_full'][0] == pytest.approx(1/3)


def test_independent_direct_retry_does_not_reuse_failed_lane():
    lengths = np.array([[4, 20]])
    direct = np.array([[[1, 4], [0, 20]]])
    full = np.array([[[0, 100], [1, 100]]])
    finished = np.array([[True, True]])
    result = study.estimate(direct, full, lengths, finished, 10, retry_direct=True)
    assert result['selected'][0].tolist() == [1., 9.]
    sensitive = study.estimate(direct, full, lengths, finished, 10, require_key=np.array([[False, True]]))
    assert sensitive['restarted'][0] == 1
    assert sensitive['selected'][0].tolist() == [.5, 107.]
    with pytest.raises(ValueError, match='independent'):
        study.estimate(direct[:, :1], full, lengths[:, :1], finished[:, :1], 10, retry_direct=True)


def test_transfer_uses_elapsed_prefix_and_full_with_matching_seed():
    cells = {}
    for seed, tokens in enumerate([300, 768, 769]):
        cells['q', seed, 0] = 1, tokens
        cells['q', seed, 2048] = 0, 1000 + seed
    report = study.serving_panel(cells, 30)
    assert report['restarted'] == 1 and report['correct'] == 2
    assert report['generated'] == 300 + 768 + 768 + 1002
    del cells['q', 2, 0]
    with pytest.raises(ValueError, match='Incomplete'):
        study.serving_panel(cells, 30)


def test_restart_decision_ignores_every_later_label():
    direct = np.array([[[1, 400], [0, 2000]]])
    full = np.array([[[1, 1000], [0, 1700]]])
    baseline = study.estimate(direct, full, direct[:, :, 1], np.ones((1, 2), bool), 768)
    direct[0, 1] = 1, 769
    full[:, :, 0] = 1
    revised = study.estimate(direct, full, direct[:, :, 1], np.ones((1, 2), bool), 768)
    assert baseline['restarted'][0] == revised['restarted'][0] == .5
    assert baseline['first_cost'][0] == revised['first_cost'][0] == 584
