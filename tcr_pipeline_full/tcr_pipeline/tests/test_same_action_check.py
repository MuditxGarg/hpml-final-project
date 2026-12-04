import json

import pytest

import same_action_check as sc


def entry(policy, n=None, budget=None, value=.5, chosen=None, rate='light'):
    return dict(rate=rate, policy=policy, n=n, budget=budget, chosen=chosen, correct_within_loose=dict(value=value))


def test_dominant_needs_the_share():
    assert sc.dominant({'1:0': 3, '1:2048': 147}, .95) == ((1, 2048), pytest.approx(.98))
    assert sc.dominant({'1:0': 30, '1:2048': 120}, .95) is None
    assert sc.dominant({}, .95) is None


def test_pairs_the_policy_cell_with_its_fixed_cell_in_either_order(tmp_path, capsys):
    summary = dict(
        actions=[entry(None, 1, 0, .7), entry('switch', value=.6, chosen={'1:0': 10}),
                 entry('mixed', value=.6, chosen={'1:0': 5, '4:0': 5})],
        paired_differences=[dict(rate='light', metric=sc.METRIC, action=[1, 0], minus='switch', questions=10,
                                 value=.1, ci95=[.02, .2])])
    rows = sc.check(summary, .95)
    assert len(rows) == 1 and rows[0]['difference'] == pytest.approx(-.1)
    assert rows[0]['ci95'] == [-.2, -.02] and rows[0]['excludes_zero']
    (tmp_path / 'summary.json').write_text(json.dumps(summary))
    sc.main(['--runs', str(tmp_path), '--output', str(tmp_path / 'out.json')])
    assert '1 pairs; 1 intervals exclude zero' in capsys.readouterr().out


def test_default_excludes_mixed_actions_and_explicit_threshold_labels_them(tmp_path, capsys):
    summary = dict(actions=[entry(None, 1, 0), entry('mixed', chosen={'1:0': 96, '4:0': 4})],
                   paired_differences=[dict(rate='light', metric=sc.METRIC, action='mixed', minus=[1, 0],
                                           questions=100, value=.04, ci95=[0, .08])])
    (tmp_path / 'summary.json').write_text(json.dumps(summary))
    sc.main(['--runs', str(tmp_path), '--output', str(tmp_path/'out.json')])
    assert json.loads((tmp_path/'out.json').read_text())['rows'] == []
    row = sc.check(summary, .95)[0]
    assert row['comparison'] == 'mixed_actions' and row['minority_jobs'] == 4


def test_mismatched_seeds_or_missing_choices_are_not_same_setting():
    fixed = dict(entry(None, 1, 0), seeds=[1], jobs=10)
    policy = dict(entry('switch', chosen={'1:0': 10}), seeds=[2], jobs=10)
    summary = dict(actions=[fixed, policy], paired_differences=[dict(rate='light', metric=sc.METRIC,
                   action='switch', minus=[1,0], questions=10, value=0, ci95=[0,0])])
    assert sc.check(summary, 1) == []
    policy['seeds'] = [1]
    policy['jobs'] = 11
    assert sc.check(summary, 1) == []


def test_legacy_fixed_entries_and_invalid_threshold():
    assert sc.check(dict(actions=[dict(rate='light', n=1, budget=0)], paired_differences=[]), 1) == []
    with pytest.raises(ValueError):
        sc.check(dict(actions=[], paired_differences=[]), 1.1)
