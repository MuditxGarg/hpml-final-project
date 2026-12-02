import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import replay_export as rx  # noqa: E402


def write_run(root):
    run = root / 'run'
    block = run / 'seed-7-contended'
    block.mkdir(parents=True)
    cells = [dict(cell='cell-0-N1-B0', seed=7, rate_label='contended', n=1, budget=0, policy=None, control=False, cell_wall_s=50.0),
             dict(cell='cell-1-N0-B0', seed=7, rate_label='contended', n=0, budget=0, policy=None, control=True, cell_wall_s=50.0)]
    (block / 'cells.json').write_text(json.dumps(cells))
    jobs = [dict(stream='target', measured=True, question_id='q1', at_s=1.0, status='completed', latency_s=5.0, n=1, budget=0,
                 parts=[{'text': 'model output must not be exported'}]),
            dict(stream='target', measured=True, question_id='q2', at_s=2.0, status='completed', latency_s=30.0, n=1, budget=0),
            dict(stream='background', at_s=3.0, status='completed', latency_s=25.0),
            dict(stream='background', at_s=4.0, status='completed', latency_s=2.0)]
    (block / 'cell-0-N1-B0.jsonl').write_text('\n'.join(json.dumps(j) for j in jobs))
    samples = [dict(at_s=0.0, metrics={rx.KV: .1, rx.RUNNING: 1, rx.WAITING: 0, rx.PREEMPT: 10}),
               dict(at_s=1.0, metrics={rx.KV: .2, rx.RUNNING: 2, rx.WAITING: 0, rx.PREEMPT: 12}),
               dict(at_s=3.0, metrics={rx.KV: .9, rx.RUNNING: 3, rx.WAITING: 4, rx.PREEMPT: 15})]
    (block / 'cell-0-N1-B0-server.jsonl').write_text('\n'.join(json.dumps(s) for s in samples))
    (run / 'manifest.json').write_text(json.dumps(dict(latency_targets_s=[10.0, 20.0], completed=['seed-7-contended'],
                                                       rates_rps=dict(contended=2.0))))
    scored = [dict(rate='contended', seed=7, n=1, budget=0, policy=None, question='q1', correct=1, correct_loose=1),
              dict(rate='contended', seed=7, n=1, budget=0, policy=None, question='q2', correct=1, correct_loose=0),
              dict(rate='light', seed=7, n=1, budget=0, policy=None, question='q2', correct=0, correct_loose=0)]
    (run / 'scored.jsonl').write_text('\n'.join(json.dumps(s) for s in scored))
    (run / 'summary.json').write_text(json.dumps(dict(actions=[dict(rate='contended', n=1, budget=0, policy=None, jobs=2,
                                                                       correct_within_loose=dict(value=.5),
                                                                       correct_within_loose_per_gpu_s=dict(value=1.5))])))
    return run


def test_export_joins_scores_by_rate_keeps_numbers_only_and_bins_background(tmp_path):
    run = write_run(tmp_path)
    out = tmp_path / 'data.js'
    rx.main(['--run', 'G', str(run), '--entries', '1:0', '--step', '2', '--output', str(out)])
    text = out.read_text()
    assert text.startswith('window.LATTE_REPLAY = ') and 'model output' not in text
    data = json.loads(text[len('window.LATTE_REPLAY = '):-2])
    entry = data['runs'][0]['rates']['contended']['entries']['1:0']
    assert [(j['on_time'], j['correct'], j['correct_on_time']) for j in entry['jobs']] == [(True, 1, 1), (False, 1, 0)]
    assert entry['series'] == [[0.0, .1, 1, 0, 0], [3.0, .9, 3, 4, 5]]      # every 2 s; preemptions counted from the start
    assert entry['background'] == [[0, 2, 1, 1]]                           # one of two late for the loose (20 s) and the tight (10 s) target
    assert entry['correct_within_loose'] == .5 and 'light' not in data['runs'][0]['rates']
