from copy import deepcopy

import numpy as np
import pytest

import thinking_stops as study


def question(name='a'):
    answers = {
        '0': dict(key='3', ok=True, ft=95),
        '256': dict(key='2', ok=False, ft=5),
        '512': dict(key='2', ok=False, ft=7),
        '1024': dict(key='2', ok=False, ft=9),
        '2048': dict(key='3', ok=True, ft=11),
    }
    trace = dict(L=2048, fin=False, b=answers)
    return dict(id=name, prompt_tokens=63, traces=[deepcopy(trace) for _ in range(16)])


def test_stop_pays_each_probe_once_and_prioritizes_the_first_accepted_match():
    data = study.make_traces([question()])
    risks = np.array([[.1, .1], [.2, .1], [.2, .3], [0., .1]])
    stops = study.choose_stops(risks, [.1, .2])
    assert stops.tolist() == [512, 1024, 2048, 512]
    assert study.choose_stops(risks, [0., .2])[-1] == 1024
    result = data.cost(np.tile(stops, 4))
    assert result[:3].tolist() == [[0, 512, 524], [0, 1024, 1045], [1, 2048, 2080]]
    assert data.cost(np.full(16, 2048), probing=False)[0].tolist() == [1, 2048, 2059]
    assert data.cost(np.zeros(16, dtype=int), probing=False)[0].tolist() == [1, 0, 95]


def test_natural_end_missing_readouts_and_future_information():
    q = question()
    natural, missing, changed = q['traces'][:3]
    natural.update(L=512, fin=True)
    for b in ('512', '1024'):
        natural['b'][b] = natural['b']['2048']
    missing['b']['256']['key'] = missing['b']['512']['key'] = None
    changed['b']['1024']['key'] = '3'
    changed['b']['2048']['ok'] = False
    changed.update(L=1700, fin=True)
    data = study.make_traces([q])
    assert not data.eligible(512)[:2].any()
    assert not data.eligible(1024)[:3].any()
    assert data.features[512][2] == data.features[512][3]
    assert data.cost(np.full(16, 2048))[0].tolist() == [1, 512, 528]
    natural['b']['512'] = dict(key='4', ok=False, ft=11)
    with pytest.raises(ValueError, match='Natural answer'):
        study.make_traces([q])


def test_threshold_search_reconsiders_rejected_exits_and_uses_training_grades_only():
    data = study.make_traces([question('a'), question('b')])
    train = data.questions == 0
    risks = np.full((32, 2), .7)
    # Eight safe exits at 1,024 exactly meet the training savings target.
    risks[:8, 1] = .1
    data.correct[1024][:8] = 1
    expected = {'savings': [0., .1], 'quality': [0., .1]}
    assert study.select_limits(data, train, risks) == expected
    data.correct[512][~train] = 1
    risks[~train] = .01
    assert study.select_limits(data, train, risks) == expected
    assert study.hindsight(data)['min_thinking_at_margin'] == 8 * (1024 + 2048) + 16 * 512


def test_held_out_grades_cannot_change_risk_predictions_or_calibration():
    questions = [question(str(i)) for i in range(6)]
    for i, q in enumerate(questions):
        for t in q['traces'][:i + 1]:
            t['b']['2048']['ok'] = False
    data = study.make_traces(questions)
    train, test = np.arange(4), np.arange(4, 6)
    inner = [(train[:2], train[2:]), (train[2:], train[:2])]
    prompt = np.arange(24, dtype=float).reshape(6, 4)
    original, rates = study.fold_risks(data, train, test, inner, prompt)
    data.correct[2048][data.questions >= 4] = 0
    changed, new_rates = study.fold_risks(data, train, test, inner, prompt)
    np.testing.assert_array_equal(original, changed)
    assert rates == new_rates
