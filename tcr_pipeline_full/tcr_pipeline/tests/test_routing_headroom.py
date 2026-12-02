import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import routing_headroom as rh  # noqa: E402


def rec(question, seed, n, b, ok, rate='light'):
    return dict(rate=rate, question=question, seed=seed, n=n, budget=b, policy=None, correct_loose=ok)


def test_ceilings_separate_luck_from_question_knowledge():
    records = []
    # q1 always needs depth; q2 is a coin flip that happens to favour (4,0) on seed 2 only.
    for s in (1, 2, 3):
        records += [rec('q1', s, 1, 0, 0), rec('q1', s, 4, 0, 0), rec('q1', s, 1, 2048, 1)]
        records += [rec('q2', s, 1, 0, 1 if s != 2 else 0), rec('q2', s, 4, 0, 1 if s == 2 else 0), rec('q2', s, 1, 2048, 0)]
    c = rh.ceilings(records, 'light')
    assert c['jobs'] == 6 and c['best_fixed'] == '1:2048' and c['best_fixed_value'] == 0.5
    assert c['same_seed_oracle'] == 1.0                      # every job has some action that was right
    # Cross-seed: q1 picks depth from its other seeds (3 right); q2 picks (1,0) on seeds 1 and 3 (right), and on seed 2
    # its other seeds favour (1,0), which is wrong there: 5 of 6.
    assert abs(c['cross_seed'] - 5 / 6) < 1e-9


def test_jobs_missing_an_action_are_left_out_and_a_rate_without_data_is_none():
    records = [rec('q1', 1, 1, 0, 1), rec('q1', 1, 4, 0, 1)]
    assert rh.ceilings(records, 'light') is None
    assert rh.ceilings(records, 'contended') is None


def test_routing_by_score_and_its_bounds():
    rates = {'a': dict(prompt_tokens=10, **{'0': 0.0, '2048': 1.0}), 'b': dict(prompt_tokens=20, **{'0': 1.0, '2048': 1.0}),
             'c': dict(prompt_tokens=30, **{'0': 0.5, '2048': 0.5}), 'd': dict(prompt_tokens=40, **{'0': 0.0, '2048': 0.0})}
    out = rh.predictors(rates, probe={'a': 1, 'b': 0, 'c': 0, 'd': 0}, shares=(.25,), draws=50)
    row = out['routing'][0]
    assert out['all_fast'] == 1.5 / 4 and out['all_depth'] == 2.5 / 4
    assert row['oracle'] == 2.5 / 4 and row['probe'] == 2.5 / 4   # thinking on 'a' alone recovers all the gain
    assert row['prompt_length'] == 1.5 / 4                        # the longest prompt, 'd', gains nothing
    assert out['all_fast'] <= row['random'] <= out['all_depth']


def test_main_refuses_to_overwrite(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'scored.jsonl').write_text('\n'.join(json.dumps(r) for r in [rec('q', 1, 1, 0, 1), rec('q', 1, 4, 0, 1), rec('q', 1, 1, 2048, 0)]))
    out = tmp_path / 'h.json'
    rh.main(['--scored', 'G', str(run), '--output', str(out)])
    assert json.loads(out.read_text())['runs'][0]['rates'][0]['cross_seed'] is None   # one seed: nothing to hold out
    try:
        rh.main(['--scored', 'G', str(run), '--output', str(out)])
        raise AssertionError('overwrote')
    except SystemExit:
        pass
