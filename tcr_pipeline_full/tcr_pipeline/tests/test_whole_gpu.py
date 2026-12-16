import pytest

import whole_gpu as study


def count(hits, seconds=100, jobs=100):
    return study.Counts(jobs, hits, hits, hits // 2, seconds, .2 * seconds, 110, 100, 90)


def block(direct, width, deep, ladder):
    return dict(zip([*study.FIXED, study.LADDER], [count(v) for v in (direct, width, deep, ladder)]))


def test_pooled_rate_and_best_fixed_reselection():
    left, right = block(8, 0, 0, 5), block(0, 8, 0, 5)
    pair = {1: left, 2: right}
    result = study.contrast(pair, study.LADDER)
    assert result['delta'] == pytest.approx(.01)
    assert result['boot_low'] == pytest.approx(-.03)
    assert result['omit_high'] == pytest.approx(-.03)
    assert result['seed_wins'] == 0
    assert study.contrast({1: left}, study.LADDER)['boot_low'] is None
    assert study.contrast({1: left}, study.LADDER)['sign_p'] is None
    left[study.LADDER] = count(7, seconds=300)
    assert study.pooled(pair)[study.LADDER].metrics()['whole'] == .03


def test_carry_both_warmups_and_do_not_learn_from_held_out_episode():
    light = {1: block(1, 2, 4, 3), 2: block(4, 3, 1, 3)}
    busy = {1: block(2, 1, 0, 2), 2: block(1, 2, 1, 2), 3: block(2, 3, 4, 1)}
    joined = study.paired_episodes(light, busy)
    assert list(joined) == [1, 2]
    assert joined[1][study.LADDER].cells == 2
    assert joined[1][study.LADDER].wall == 200
    learned, chosen = study.select_by_load(light, busy)
    assert learned == {1: ('1:0', '4:0'), 2: ('1:2048', '1:0')}
    assert chosen[1].loose == 2 and chosen[2].loose == 2
    frozen, chosen = study.select_by_load(light, busy, ('4:0', '1:0'))
    assert frozen[1] == frozen[2]
    assert chosen[1].loose == chosen[2].loose == 4


def test_break_even_intersection_including_changes_in_wall_time():
    light, busy = block(1, 9, 2, 6), block(9, 1, 3, 6)
    ranges = study.winning_ranges(light, busy, study.LADDER)
    assert ranges['intervals'][0] == pytest.approx((3/8, 5/8))
    assert not ranges['includes_light'] and not ranges['includes_busy']
    busy['1:0'] = count(9, 124)
    light[study.LADDER] = count(6, 96)
    ranges = study.winning_ranges(light, busy, study.LADDER)
    for i in range(100):
        p = (i + .3) / 100
        def actual(a):
            return ((1-p) * light[a].loose + p * busy[a].loose) / ((1-p) * light[a].wall + p * busy[a].wall)
        assert any(lo < p < hi for lo, hi in ranges['intervals']) == (
            actual(study.LADDER) > max(actual(f) for f in study.FIXED))


def test_matching_ties_and_multiplicity():
    row = block(3, 4, 5, 4)
    study.check_block(row)
    row['4:0'] = count(3, jobs=90)
    with pytest.raises(ValueError, match='Unmatched'):
        study.check_block(row)
    del row['4:0']
    with pytest.raises(ValueError, match='Incomplete'):
        study.check_block(row)
    assert study.sign_pvalue([0., 0., 0.]) == 1
    assert study.sign_pvalue([1., 0., 2., 3.]) == .125
    rows = [dict(sign_p=p) for p in [.04, .1, .03, None]]
    study.adjust(rows)
    assert [r['holm_p'] for r in rows[:3]] == pytest.approx([.09, .1, .09])
    assert 'holm_p' not in rows[3]
