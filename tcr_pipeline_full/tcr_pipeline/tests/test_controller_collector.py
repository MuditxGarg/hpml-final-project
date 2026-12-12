"""Exercise the eight-condition report path with CPU-only fake serving."""
import csv
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'cluster'))
import controller_report as report
import controller_study as study
import matched_real_answers as matched
from test_matched_real_answers import questions
from test_real_answer_validation import Tokenizer
from test_sustained_calibration import fake_server  # noqa: F401


def test_complete_matrix_collects_and_preserves_missing_power_warning(fake_server, tmp_path, monkeypatch):
    monkeypatch.setattr(matched, 'load_tokenizer', lambda model, revision: Tokenizer())
    cohort = [dict(questions()[i % 5], id=f'q{i}') for i in range(75)]
    bundle = tmp_path / 'bundle'
    (bundle / 'cohort').mkdir(parents=True)
    original = [dict(kind='threshold', name='kv-ladder', fallback='1:0',
                     rules=[dict(action='1:2048', kv_below=.5), dict(action='4:0', kv_below=.8)]),
                dict(kind='mixture', name='mix-kv-ladder', shares={'1:0': .07666666666666666,
                                                               '1:2048': .595, '4:0': .3283333333333333})]
    settings = dict(root=str(tmp_path), bundle=str(bundle), curated_output=str(tmp_path / 'report'),
                    repo=str(Path(__file__).resolve().parents[3]), assets=str(tmp_path))
    files = {
        'cohort/plan': dict(questions=cohort), 'cohort/gold': {q['id']: '1' for q in cohort},
        'prompts': cohort + [dict(id='b0', thinking='bg', nothinking='bg')],
        'lengths': {'200': [200]}, 'hardware': {'device': 'fake CPU HTTP server'},
        'policies': study.policies(original), 'protocol': {'fixture': True},
        'calibration': dict(status='complete', reference_budget=200, latency_targets_s=[.4, 8.],
                            light_rate_rps=3., contended_rate_rps=10.)}
    for name, data in files.items():
        study.write(bundle / (name + '.json'), data)
    (bundle / 'design.md').write_text('Matched CPU test workload.\n')
    (bundle / 'approved-plan.md').write_text('Legacy archive note.\n')
    study.write(bundle / 'SHA256.json', {})
    attempt = tmp_path / 'attempt-1'
    run = attempt / 'runs/seed-5'
    argv = ['run', '--url', fake_server, '--model', 'fake', '--out', str(run), '--no-gpu', '--seeds', '5',
            '--actions', '1:0', '4:0', '1:2048', '--schedules', 'square', '--phase-s', '.125',
            '--target-fraction', '7.5', '--warmup', '.3', '--timeout', '30', '--idle-timeout', '30',
            '--idle-stable', '.1', '--metrics-interval', '.05', '--hardware-json', str(bundle / 'hardware.json')]
    for option, name in [('plan', 'cohort/plan'), ('calibration', 'calibration'), ('lengths', 'lengths'),
                         ('prompts', 'prompts'), ('policies', 'policies')]:
        argv += ['--' + option, str(bundle / (name + '.json'))]
    matched.main(argv)
    study.write(attempt / 'execution.json', dict(status='complete', comparison_started=True))
    study.write(tmp_path / 'watchdog.json', dict(attempts=[dict(output=str(attempt))]))

    def invoke(command, **kwargs):
        # Exercise the real assembly/scoring code without a separate GPU environment
        # or symbolic-math dependency; the fake server always returns the integer 1.
        arguments = matched.build_parser()[0].parse_args(command[2:])
        if command[2] == 'score':
            arguments.draws = 20
            matched.score(arguments, verifier=lambda gold, pred: gold == pred)
        else:
            arguments.fn(arguments)

    monkeypatch.setattr(report, 'subprocess', SimpleNamespace(run=invoke))
    report.collect(settings)
    output = Path(settings['curated_output'])
    assert (output / 'design.md').read_text() == 'Matched CPU test workload.\n'
    assert not (output / 'approved-plan.md').exists()
    summary = study.read(output / 'summary.json')
    assert len(summary['blocks_scored']) == 1 and len(summary['cells']) == 8
    assert {report.entry(a) for a in summary['actions']} == {
        '1:0', '4:0', '1:2048', 'kv-ladder', 'two-action-kv', 'mix-kv-ladder', 'mix-two-action-kv',
        matched.HINDSIGHT}
    assert not any(line.startswith('| '+matched.HINDSIGHT+' |') for line in (output/'README.md').read_text().splitlines())
    assert len(report.rows(output / 'scored.jsonl')) == 75 * 7
    assert study.read(output / 'manifest.json')['policies'] == study.policies(original)
    assert len(list(csv.DictReader((output / 'background-by-phase.csv').open()))) == 8 * 8
    assert len(list(csv.DictReader((output / 'policy-decisions.csv').open()))) == 75 * 4
    assert len(list((output / 'figures').glob('*.png'))) == 7
    primary = study.read(output / 'primary.json')
    assert primary['power_warnings'] and not primary['supports_efficiency_claim']
    assert 'not verified' in (output / 'README.md').read_text()
    assert study.read(tmp_path / 'collection.json')['complete_seed_blocks'] == 1
