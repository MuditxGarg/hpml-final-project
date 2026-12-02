import json

import pytest

import background_harm as bh


def cell(block, n=None, budget=None, policy=None, tight=50, loose=90, jobs=100, rate='contended', correct=10):
    return dict(block=block, rate=rate, seed=1, n=n, budget=budget, policy=policy, background_jobs=jobs,
                background_within_tight=tight, background_within_loose=loose, background_p95_s=20., preemptions=0.,
                kv_cache_max=.9, target_correct_loose=correct)


def write_run(path, cells):
    path.mkdir()
    (path / 'summary.json').write_text(json.dumps(dict(cells=cells)))
    return path


def test_rows_set_each_entry_against_the_mean_control_of_its_block(tmp_path):
    run = write_run(tmp_path / 'run', [
        cell('b1', n=0, budget=0, tight=80), cell('b1', n=0, budget=0, tight=60, correct=0),  # two control segments
        cell('b1', n=1, budget=0, tight=65), cell('b1', policy='kv-switch', tight=68), cell('b1', policy='kv-ladder', tight=30),
        cell('b2', n=0, budget=0, tight=90), cell('b2', policy='kv-switch', tight=40), cell('b2', policy='kv-ladder', tight=45)])
    rows = bh.block_rows([run])
    first = {r['entry']: r for r in rows if r['block'] == 'b1'}
    assert first['control']['bg_tight'] == pytest.approx(.7)
    assert first['(1,0)']['bg_tight_minus_control'] == pytest.approx(-.05)
    assert first['kv-ladder']['bg_tight_minus_control'] == pytest.approx(-.4)
    summary = {r['entry']: r for r in bh.summarize(rows)}
    assert summary['kv-switch']['blocks'] == 2 and summary['kv-switch']['bg_tight'] == pytest.approx(.54)
    compared = bh.pair(rows, 'kv-switch', 'kv-ladder')['by_rate']['contended']
    assert (compared['first_higher'], compared['total']) == (1, 2)


def test_main_writes_json_and_a_table(tmp_path, capsys):
    run = write_run(tmp_path / 'run', [cell('b1', n=0, budget=0), cell('b1', n=4, budget=0, tight=10)])
    bh.main(['--runs', str(run), '--pair', '(4,0)', 'control', '--output', str(tmp_path / 'harm.json')])
    result = json.loads((tmp_path / 'harm.json').read_text())
    assert [r['entry'] for r in result['summary']] == ['(4,0)', 'control']
    assert '| contended | (4,0) | 1 |' in capsys.readouterr().out
