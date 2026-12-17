from fractions import Fraction
from itertools import product
from random import Random

import pytest

import prefix_bounds as study


def test_readouts_and_no_extra_probe_on_natural_end():
    t = dict(L=1024, b={'256': dict(ft=9, key=None, ok=False),
                        '512': dict(ft=11, key='a', ok=True),
                        '1024': dict(ft=13, key='b', ok=False),
                        '2048': dict(ft=15, key='a', ok=True)})
    assert study.options(t, study.CHECKS) == [study.Exit(512, 1, 512, 532), study.Exit(2048, 1, 1024, 1059)]
    assert study.options(t, study.CHECKS, skip=True) == [study.Exit(512, 1, 512, 523),
                                                       study.Exit(2048, 1, 1024, 1039)]
    t['L'] = 110
    assert study.options(t, study.CHECKS) == [study.Exit(2048, 1, 110, 125)]


def test_cap_frontier_counts_unfinished_answers_as_wrong():
    traces = [dict(b={'0': dict(ok=ok, ft=n)}) for n, ok in [(12, True), (200, False), (18, True)]]
    result = study.direct_caps(traces)
    assert result['direct']['generated'] == 230
    assert result['strongest_cap']['cap'] == 18
    assert result['strongest_cap']['generated'] == 48
    assert result['strongest_cap']['correct'] == 2


def count(y):
    return sum(x.hit for x in y), sum(x.generated for x in y)


def test_optima_and_required_mistakes_against_joint_enumeration():
    rng = Random(23)
    for _ in range(14):
        choices = [[study.Exit(b, rng.randrange(2), b, b + rng.randrange(1, 22)) for b in (256, 512, 2048)]
                   for _ in range(5)]
        full = [row[-1] for row in choices]
        minimum = max(0, count(full)[0] - 1)
        all_paths = list(product(*choices))
        for mode in study.MODES:
            admissible = [path for path in all_paths if count(path)[0] >= minimum
                          and (mode != 'no_lost' or all(x.hit >= y.hit for x, y in zip(path, full)))
                          and (mode != 'correct_exits' or not any(x.wrong_exit for x in path))]
            solution = study.optimum(choices, full, minimum, mode)
            assert solution['cheapest']['generated'] == min(count(p)[1] for p in admissible)
            best = max(Fraction(*count(p)) for p in admissible)
            assert solution['efficient']['correct_per_1000'] == pytest.approx(1000 * float(best))
        for ref in [dict(correct=k, generated=1000) for k in range(1, 5)]:
            wins = [p for p in all_paths if count(p)[0] * ref['generated'] > count(p)[1] * ref['correct']]
            result = study.necessary_errors(choices, full, minimum, ref)
            assert result['possible'] == bool(wins)
            if wins:
                assert result['minimum_wrong_early'] == min(sum(x.wrong_exit for x in p) for p in wins)


def test_strict_win_excludes_equal_rate():
    only = [study.Exit(2048, 1, 999, 1000)]
    assert not study.necessary_errors([only], only, 1, dict(correct=1, generated=1000))['possible']
    with pytest.raises(ValueError, match='feasible'):
        study.optimum([only], only, 2, 'any')
