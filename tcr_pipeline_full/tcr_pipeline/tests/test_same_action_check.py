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
