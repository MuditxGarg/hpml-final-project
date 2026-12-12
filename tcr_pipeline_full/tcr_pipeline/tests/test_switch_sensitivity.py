import json

import pytest

import switch_sensitivity as ss
from sustained_calibration import KV


def write_cell(block_dir, name, kv_at, targets, policy=None, rate='light', n=None, budget=None):
    (block_dir / f'{name}-server.jsonl').write_text(''.join(json.dumps(dict(at_s=t, metrics={KV[0]: v})) + '\n' for t, v in kv_at))
    rows = [dict(stream='background', at_s=1.)] + [dict(stream='target', measured=True, question_id=f'q{i}', at_s=t, n=a[0], budget=a[1], policy=policy)
                                                   for i, (t, a) in enumerate(targets)]
    (block_dir / f'{name}.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    return dict(cell=name, rate_label=rate, schedule=None, control=False, policy=policy, n=n, budget=budget)


def test_mean_uses_the_window_before_the_newest_sample():
    times, values = [0., 10., 20., 30.], [1., .2, .2, .2]
    assert ss.mean_before(times, values, 30.5, 15) == pytest.approx(.2)
    assert ss.mean_before(times, values, 30.5, 30) == pytest.approx(.4)
    assert ss.mean_before(times, values, -1, 30) is None


def test_shares_and_the_replay_of_live_decisions(tmp_path):
    run = tmp_path / 'run'
    block = run / 'seed-1-light'
    block.mkdir(parents=True)
    low = [(float(t), .2) for t in range(0, 200)]
    high = [(float(t), .8) for t in range(0, 200)]
    cells = [write_cell(block, 'cell-0-P-kv-switch', low, [(100., (1, 2048)), (150., (1, 0))], policy='kv-switch'),
             write_cell(block, 'cell-1-N1-B0', high, [(100., (1, 0))], n=1, budget=0),
             dict(cell='cell-2-N0-B0', control=True)]
    (block / 'cells.json').write_text(json.dumps(cells))
    (run / 'manifest.json').write_text(json.dumps(dict(completed=['seed-1-light'])))
    result = ss.analyse([run], .5, [60.], [0., .4])
    by = {(r['level'], r['offset']): r for r in result['table']}
    assert by[('light', 0.)]['jobs'] == 3 and by[('light', 0.)]['depth_share'] == pytest.approx(2 / 3)
    assert by[('light', .4)]['depth_share'] == pytest.approx(1.)
    assert result['replay']['jobs'] == 2 and result['replay']['matches'] == 1
    assert result['replay']['mismatches'][0]['question'] == 'q1'
