from itertools import permutations, product

import numpy as np
import pytest

import vote_cancellation as vote


def sample(key, length, ok=False):
    return dict(key=key, ft=length, ok=ok)


def one(samples):
    return vote.panel(samples, np.array([[0, 1, 2, 3]]))


def test_ties_pending_early_lane_and_abstentions():
    assert vote.representative((2, 1, 1, 2)) == 0
    assert vote.representative((0, 1, 2, 0)) == 1
    assert vote.representative((0, 0, 0, 0)) == vote.NO_ANSWER
    assert vote.possible((2, 2, 5, 5)) == {0}
    # The key cannot change, but the output at the missing earlier index can.
    assert vote.possible((5, 2, 2, 2)) == {0, 1}
    assert vote.possible((1, 2, 2, 5)) == {0, 1}
    assert vote.possible((0, 2, 2, 5)) == {1}


def test_certificates_match_adversarial_completions():
    # A challenger either repeats an observed key or takes all the undecided votes.
    _, certain, _ = vote.tables()
    for state in product(range(6), repeat=4):
        full = [x for x in state if 0 < x < vote.PENDING]
        pending = state.count(vote.PENDING)
        if not full:
            expected = pending == 0
        else:
            first = sorted(set(full), key=lambda x: (-full.count(x), state.index(x)))[0]
            i = state.index(first)
            expected = vote.PENDING not in state[:i]
            for rival in set(range(1, 5)) - {first}:
                count = full.count(rival) + pending
                j = state.index(rival) if rival in state else 4
                expected &= count < full.count(first) or (count == full.count(first) and i < j)
        assert certain[np.array(state) @ vote.WEIGHTS] == expected


def test_cancel_partly_generated_answers_and_do_not_charge_after_completion():
    row = one([sample('a', 10, True), sample('a', 20, True), sample('b', 40), sample('b', 80)])
    assert row['fixed4']['tokens'] == 150
    assert row['parallel']['rounds'] == 20 and row['parallel']['tokens'] == 70
    assert row['delay32']['tokens'] == 122 and row['delay128']['tokens'] == 150
    assert row['pairs']['tokens'] == 30 and row['pairs']['rounds'] == 20
    assert row['serial']['tokens'] == row['serial']['rounds'] == 30
    assert row['parallel']['after_two'] == 1


def test_repeat_can_reverse_the_winner_and_round_ties_are_simultaneous():
    row = one([sample('a', 40, True), sample('b', 10), sample('b', 20), sample('a', 30, True)])
    assert row['parallel']['rounds'] == 40
    assert row['first_repeat']['lost'] == 1 and row['first_repeat']['rounds'] == 20
    same = one([sample('a', 20, True), sample('b', 10), sample('b', 20), sample('a', 20, True)])
    assert same['first_repeat']['correct'] == 1 and same['first_repeat']['changed'] == 0


def test_empty_answers_and_caps_are_charged_even_if_nobody_votes():
    row = one([sample(None, 2048) for _ in range(4)])
    for policy in ('parallel', 'pairs', 'serial', 'first_repeat'):
        assert row[policy]['tokens'] == 8192 and row[policy]['correct'] == 0
    with pytest.raises(ValueError):
        one([sample(None, 256, True) for _ in range(4)])


def test_shuffling_the_archive_preserves_all_ordered_totals():
    data = [sample(None, 10), sample('x', 5, True), sample('y', 8),
            sample('x', 4), sample('a', 10, True), sample('y', 5)]
    draws = np.array(list(permutations(range(len(data)), 4)))
    result = vote.panel(data, draws)
    assert result == vote.panel(list(reversed(data)), draws)
    assert all(result[k]['changed'] == 0 for k in ('parallel', 'serial', 'pairs'))
    assert result['fixed4']['tokens'] >= result['delay128']['tokens'] >= result['parallel']['tokens']
    assert result['parallel']['rounds'] <= result['fixed4']['rounds'] <= result['fixed4']['tokens']
    for info in result.values():
        assert info['correct'] == result['fixed4']['correct'] + info['gained'] - info['lost']
