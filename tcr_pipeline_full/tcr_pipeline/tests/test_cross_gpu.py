import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cross_gpu  # noqa: E402


def entry(rate, n, b, value, policy=None, per_gpu_s=1.0):
    return dict(rate=rate, n=n, budget=b, policy=policy, jobs=150, gpu_power_mean_w=100.0,
                correct_within_loose=dict(value=value, ci95=[value - .05, value + .05]),
                correct_within_loose_per_gpu_s=dict(value=per_gpu_s, ci95=[per_gpu_s, per_gpu_s]))


def diff(rate, action, minus, value, low, high, metric='correct_within_loose'):
    return dict(rate=rate, metric=metric, action=action, minus=minus, value=value, ci95=[low, high])


def write_run(tmp_path, actions, diffs, status='complete', skipped=()):
    cal, run = tmp_path / 'cal', tmp_path / 'run'
    cal.mkdir(); run.mkdir()
    (cal / 'calibration.json').write_text(json.dumps(dict(status='complete', light_rate_rps=1.0, contended_rate_rps=2.0,
                                                          idle_p95_s=5.0, latency_targets_s=[10.0, 20.0])))
    (run / 'summary.json').write_text(json.dumps(dict(status=status, actions=actions, paired_differences=diffs,
                                                    blocks_scored=['b1'], blocks_skipped=list(skipped))))
    return cal, run


def test_ties_are_all_kept_and_gaps_are_read_in_either_orientation(tmp_path):
    actions = [entry('contended', 1, 0, .70), entry('contended', 4, 0, .70), entry('contended', 1, 2048, .40),
               entry('contended', None, None, .71, policy='kv-ladder', per_gpu_s=.5)]
    diffs = [diff('contended', [1, 0], 'kv-ladder', -.01, -.04, .02),         # stored as fixed minus controller
             diff('contended', 'kv-ladder', [4, 0], .01, -.02, .04),
             diff('contended', [1, 0], [4, 0], 0.0, -.03, .03), diff('contended', [1, 0], [1, 2048], .30, .25, .35)]
    cal, run = write_run(tmp_path, actions, diffs)
    out = tmp_path / 'out'
    cross_gpu.main(['--gpu', 'G', str(cal), str(run), '--output', str(out)])
    row = json.loads((out / 'cross-gpu.json').read_text())['rows'][0]
    assert row['best_fixed'] == ['(1,0)', '(4,0)']
    assert row['controller_minus_best']['(1,0)'] == dict(value=.01, ci95=[-.02, .04])
    assert row['controller_verdict'] == 'tracks' and row['rate_rps'] == 2.0
    assert row['one_minus_depth']['value'] == .30
    assert '| G | contended |' in (out / 'README.md').read_text()


def test_verdicts():
    assert cross_gpu.verdict(dict(value=.1, ci95=[.01, .2])) == 'beats'
    assert cross_gpu.verdict(dict(value=-.1, ci95=[-.2, -.01])) == 'trails'
    assert cross_gpu.verdict(dict(value=0, ci95=[-.1, .1])) == 'tracks'
    assert cross_gpu.verdict(None) == 'missing'


def test_a_deadline_stopped_run_is_accepted_and_its_skipped_blocks_are_listed(tmp_path):
    actions = [entry('light', 1, 0, .70), entry('light', None, None, .71, policy='kv-ladder')]
    cal, run = write_run(tmp_path, actions, [diff('light', 'kv-ladder', [1, 0], .01, -.02, .04)],
                         status='partial_deadline', skipped=['seed-2-light'])
    out = tmp_path / 'out'
    cross_gpu.main(['--gpu', 'G', str(cal), str(run), '--output', str(out)])
    assert 'not run: seed-2-light' in (out / 'README.md').read_text()


def test_an_unfinished_run_is_refused(tmp_path):
    import pytest
    cal, run = write_run(tmp_path, [entry('light', 1, 0, .70)], [], status='running')
    with pytest.raises(SystemExit):
        cross_gpu.main(['--gpu', 'G', str(cal), str(run), '--output', str(tmp_path / 'out')])


def test_background_harm_is_tabled_per_entry(tmp_path):
    actions = [entry('contended', 1, 0, .70), entry('contended', 4, 0, .60), entry('contended', 1, 2048, .40),
               entry('contended', None, None, .69, policy='kv-ladder')]
    diffs = [diff('contended', 'kv-ladder', [1, 0], -.01, -.04, .02), diff('contended', [1, 0], [4, 0], .1, .05, .15),
             diff('contended', [1, 0], [1, 2048], .3, .25, .35)]
    cal, run = write_run(tmp_path, actions, diffs)
    summary = json.loads((run / 'summary.json').read_text())
    cell = lambda n, b, tight, policy=None: dict(rate='contended', n=n, budget=b, policy=policy, background_jobs=100, background_within_tight=tight)
    summary['cells'] = [cell(0, 0, 80), cell(0, 0, 70), cell(1, 0, 60), cell(4, 0, 20), cell(None, None, 25, 'kv-ladder')]
    (run / 'summary.json').write_text(json.dumps(summary))
    cross_gpu.main(['--gpu', 'G', str(cal), str(run), '--output', str(tmp_path / 'out')])
    row = json.loads((tmp_path / 'out' / 'cross-gpu.json').read_text())['rows'][0]
    assert row['background_within_tight'] == {'control': .75, '(1,0)': .6, '(4,0)': .2, 'kv-ladder': .25}
    assert '| G | contended | 0.750 | 0.600 | 0.200 | - | 0.250 |' in (tmp_path / 'out' / 'README.md').read_text()
