import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import freeze_question_ladder as fq  # noqa: E402
import load_policy as lp  # noqa: E402

BASE = dict(kind='threshold', name='kv-ladder', fallback='1:0', rules=[dict(action='1:2048', kv_below=.5), dict(action='4:0', kv_below=.8)])


def test_threshold_is_the_smallest_share_within_tolerance_of_all_depth():
    # 10 questions; only the 3 with the highest scores gain from thinking.
    rates = {f'q{i}': {'0': 0.0 if i < 3 else 1.0, '2048': 1.0, 'prompt_tokens': 1} for i in range(10)}
    scores = {f'q{i}': 1.0 - i / 10 for i in range(10)}
    share, threshold, table = fq.tuning_threshold(rates, scores, tolerance=0.0, grid=(.2, .3, .4))
    assert share == .3 and threshold == scores['q2'] and table['all_depth'] == 1.0


def test_ladder_keeps_the_kv_limits_and_adds_the_question_condition():
    policy = lp.Threshold(fq.ladder('qkv-ladder', {'a': .5, 'b': .0}, .1, BASE))
    signal = dict(kv=.3, waiting=0, running=1, age_s=0)
    assert policy.choose(signal, 1, 'a')[0] == (1, 2048) and policy.choose(signal, 1, 'b')[0] == (1, 0)
    assert policy.choose(dict(signal, kv=.6), 1, 'a')[0] == (4, 0)


def test_random_flags_match_the_count_and_are_reproducible():
    cohort = {f'q{i}': 0. for i in range(20)}
    a, b = fq.random_flags(cohort, 7, 1), fq.random_flags(cohort, 7, 1)
    assert a == b and sum(a.values()) == 7 and set(a) == set(cohort)
