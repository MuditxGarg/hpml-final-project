import numpy as np
import pytest

import prefix_policy as study


def questions(n=13):
    rng = np.random.default_rng(340)
    records = []
    for i in range(n):
        q = dict(id=f'q{i}', prompt_tokens=int(50 + i), traces=[])
        for lane in range(16):
            answers = {str(b): dict(key=rng.choice(['a', 'b', None]), ft=int(5+j), ok=bool(rng.integers(2)))
                       for j, b in enumerate(study.B)}
            q['traces'].append(dict(L=int(rng.choice([256, 512, 701, 1500, 2048])), b=answers))
        records.append(q)
    return records


def test_tied_threshold_sweep_is_exhaustive_and_earliest():
    data = study.Paths(questions())
    scores = np.random.default_rng(46).integers(-3, 8, size=data.valid.shape).astype(float)
    scores[~data.valid] = np.inf
    cutoffs = study.select(scores, data.probed)
    full, thinking = data.base[:, -1, :2].sum(axis=0)
    choices = []
    for limit in [None, *np.unique(scores[np.isfinite(scores)])]:
        stops = study.apply(scores, limit)
        correct, used, _ = data.outcomes(stops).sum(axis=0)
        choices.append((correct, thinking - used, limit))
    feasible = [v for v in choices if v[1] * 4 >= thinking]
    safe = [v for v in choices if (full - v[0]) * 100 <= len(scores)]
    assert cutoffs['savings'] == max(feasible, key=lambda v: v[:2])[2]
    assert cutoffs['quality'] == max(safe, key=lambda v: (v[1], v[0]))[2]
    assert study.select(np.full_like(scores, np.inf), data.probed) == dict(
        infeasible=True, savings=None, quality=None)
    assert study.apply(np.array([[.6, .2, .1], [.3, .4, .1], [np.inf, .8, .9]]), .35).tolist() == [2, 1, 4]


def test_only_visible_evidence_and_charging_on_fallback():
    records = questions(1)
    t = records[0]['traces'][0]
    t['L'] = 1500
    for b, key in zip(study.CHECKS, [None, 'x', 'x']):
        t['b'][str(b)]['key'] = key
    data = study.Paths(records)
    assert data.valid[0].tolist() == [False, True, True]
    assert data.agree[0].tolist() == [False, False, True]
    assert data.probed[0, :, 2].tolist() == [5, 262, 525, 1045, 1530]
    assert data.base[0, -1, 2] == 1509
    t['L'] = 512
    t['b']['2048']['key'] = 'other'
    data = study.Paths(records)
    assert not data.valid[0].any()
    assert data.probed[0, -1, 2] == 512 + 6 + 9
    assert study.visible(24, [('a', 3), (None, 4)]) is None


def test_no_use_of_later_test_readouts_grades_or_lengths():
    records = questions()
    hidden = np.random.default_rng(7).normal(size=(13, 20))
    train, test = np.arange(10), np.arange(10, 13)
    data = study.Paths(records)
    z = study.project(hidden, train)
    raw = (hidden - hidden[train].mean(axis=0)) / hidden[train].std(axis=0) / np.sqrt(hidden.shape[1])
    np.testing.assert_allclose(z @ z[train].T, raw @ raw[train].T, atol=1e-10)
    scores = study.fit(data, hidden, train, test)
    for q in records[10:]:
        for t in q['traces']:
            if t['L'] > 256:
                t['L'] = 1231
            for b in ('512', '1024', '2048'):
                t['b'][b].update(key='hidden', ft=13)
            for a in t['b'].values():
                a['ok'] = not a['ok']
    changed = study.fit(study.Paths(records), hidden, train, test)
    for k in study.KEYS:
        np.testing.assert_allclose(scores[k][:, 0], changed[k][:, 0])
        assert np.isinf(scores[k][data.q < 10]).all()
    with pytest.raises(ValueError, match='overlap'):
        study.fit(data, hidden, train, train)


def test_paired_units_and_net_changes():
    data = study.Paths(questions(6))
    policies = dict(full=np.full(len(data.q), 4), direct=np.zeros(len(data.q), dtype=int),
                    first=study.first(data.valid))
    result = study.evaluate(data, policies, draws=20)
    assert result['full']['gap']['ci95'] == pytest.approx([0, 0])
    assert result['direct']['screen'] is None
    row = result['first']
    assert row['correct'] - result['full']['correct'] == row['gained'] - row['lost']
    assert row['wrong_early'] >= row['lost']
