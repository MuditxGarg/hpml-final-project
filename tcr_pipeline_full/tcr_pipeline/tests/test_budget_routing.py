from itertools import product

import numpy as np
import pytest

import budget_routing as study


def test_table_and_selective_draft_bound_charge_real_work():
    answers = {str(b): dict(ft=10, ok=False, key='1') for b in study.BUDGETS}
    answers['0'] = dict(ft=180, ok=True, key='2')
    answers['256'] = dict(ft=5, ok=True, key='2')
    traces = [dict(L=500, b=answers), dict(L=256, b={**answers, '256': answers['2048']})]
    rows = [dict(traces=traces)]
    assert study.outcomes(rows).tolist() == [[
        [[1, 180], [1, 261], [0, 510], [0, 510], [0, 510]],
        [[1, 180], [0, 266], [0, 266], [0, 266], [0, 266]]]]
    bound = study.selective_bound(rows)
    assert (bound['paths_with_match'], bound['max_correct'], bound['min_tokens']) == (1, 1, 436 + 256)
    answers['0']['key'] = answers['256']['key'] = None
    assert study.selective_bound(rows)['paths_with_match'] == 0


@pytest.mark.parametrize('actions', [[0, 4], range(5)])
@pytest.mark.parametrize('margin', [None, 0, 2])
def test_optimal_matches_enumeration_including_zero_success_choices(actions, margin):
    rng = np.random.default_rng(102)
    table = rng.integers([0, 100], [9, 300], size=(4, 5, 2))
    table[1, :, 0] = 0
    def value(route):
        correct, tokens = table[np.arange(4), route].sum(axis=0)
        if margin is not None and correct < table[:, 4, 0].sum() - margin:
            return -1
        return correct / tokens
    expected = max(value(route) for route in product(actions, repeat=4))
    assert value(study.optimal(table, actions, margin)) == expected


def test_price_selection_fallback_and_eligibility():
    estimates = np.array([[[.35, 500], [.49, 200], [.6, 550], [.7, 1100], [.8, 1500]]])
    assert study.choices(estimates, 'prompt', [0, .5]).tolist() == [[4], [1]]
    assert study.choices(estimates, 'guarded', [.5]).tolist() == [[2]]
    assert study.choices(estimates, 'two_actions', [.5]).tolist() == [[0]]
    wrong = estimates.copy()
    wrong[0, 0, 0] = 1
    assert study.choose_price(estimates, wrong, 'prompt') is None


def test_no_held_out_labels_can_affect_predictions_or_price():
    rng = np.random.default_rng(102)
    x = rng.normal(size=(40, 8))
    labels = np.stack([rng.random((40, 5)), rng.uniform(100, 2000, (40, 5))], axis=2)
    a, b = np.arange(30), np.arange(30, 40)
    first, price = study.fit_fold(x, labels, a, b, 17)
    labels[b] = -1e6
    changed, price2 = study.fit_fold(x, labels, a, b, 17)
    assert price == price2
    for name in first:
        np.testing.assert_array_equal(first[name], changed[name])
    with pytest.raises(ValueError, match='overlap'):
        study.fit_fold(x, labels, a, a, 17)


def test_fold_mixture_and_paired_ratios():
    table = np.array([[[n, 100], [0, 150], [1, 200], [3, 250], [10, 300]] for n in [2, 6, 10, 12]])
    result = study.summarize(table, {'test': np.array([0, 4, 4, 4])}, np.array([1, 1, 2, 2]),
                             np.array([1, 2, 4, 5]), draws=100)['arms']['test']
    assert result['correct_per_1000']['value'] == 32
    assert result['efficiency_gap']['value'] == -43
    assert result['matched_random']['accuracy']['value'] == (6 + 8 + 10 + 10) / 64
    assert result['hard_gap'] == 0
    assert not result['passes']
    assert study.mixture_frontier([(1, 500), (.2, 100), (.3, 300)], 300) == pytest.approx(.6)
    assert study.mixture_frontier([(1, 500)], 300) is None
