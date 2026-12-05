import json
import os
import signal
import subprocess
import sys
import threading
import time
import types

import pytest

import cluster_job as c
import matched_real_answers as m
from test_matched_real_answers import run_inputs
from test_real_answer_validation import Tokenizer
from test_sustained_calibration import fake_server  # noqa: F401  (pytest fixture)

LOG = 'INFO [kv_cache_utils.py:2327] GPU KV cache size: 55,664 tokens, Maximum concurrency for 5,120 tokens per request: 10.87x\n'


def test_kv_tokens_reads_the_last_reported_size():
    assert c.kv_tokens(LOG) == 55664
    assert c.kv_tokens(LOG + LOG.replace('55,664', '301,248')) == 301248
    assert c.kv_tokens('no such line') is None


def test_wait_ready_fails_fast_when_the_server_dies_or_times_out():
    dead = subprocess.Popen([sys.executable, '-c', 'pass'])
    dead.wait()
    with pytest.raises(SystemExit, match='exited before it was ready'):
        c.wait_ready('http://127.0.0.1:9', pid=dead.pid, timeout=30, sleep=lambda s: None)
    now = [0.]
    with pytest.raises(SystemExit, match='not ready within 10 s'):
        c.wait_ready('http://127.0.0.1:9', timeout=10, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))


def test_deadline_comes_from_the_explicit_end_or_the_slurm_job():
    args = types.SimpleNamespace(end_epoch=1000., margin_s=100.)
    assert c.deadline(args, env={}) == 900.
    args.end_epoch = None
    assert c.deadline(args, env={}) is None
    assert c.deadline(args, env={'SLURM_JOB_ID': '7'}, end_of_job=lambda job: 5000. if job == '7' else None) == 4900.
    assert c.deadline(args, env={'SLURM_JOB_ID': '7'}, end_of_job=lambda job: None) is None
    assert c.slurm_end_epoch('7', run=lambda *a, **k: '2026-11-29T04:00:00\n') == pytest.approx(
        __import__('datetime').datetime(2026, 11, 29, 4).timestamp())
    assert c.slurm_end_epoch('7', run=lambda *a, **k: 'N/A\n') is None


def test_task_argv_starts_resumes_or_refuses(tmp_path):
    args = c.parse_args(['--task', 'matched', '--out', str(tmp_path / 'run'), '--session-dir', 'x', '--', '--seeds', '5'])
    first = c.task_argv(args, 'hw.json', 1234.4)
    assert first[2:] == ['run', '--seeds', '5', '--url', 'http://127.0.0.1:8001', '--model', 'm',
                         '--tokenizer', 'Qwen/Qwen3-1.7B', '--tokenizer-revision', '70d244cc86ccca08cf5af4e1e306ecf908b1ad5e',
                         '--hardware-json', 'hw.json', '--out', str(tmp_path / 'run'), '--deadline-epoch', '1234']
    other = c.parse_args(['--task', 'matched', '--out', str(tmp_path / 'other'), '--session-dir', 'x', '--model-name', 'Qwen/Qwen3-8B',
                          '--model-revision', 'b968826d', '--', '--seeds', '5'])
    argv = c.task_argv(other, 'hw.json', None)
    assert argv[argv.index('--tokenizer') + 1] == 'Qwen/Qwen3-8B' and argv[argv.index('--tokenizer-revision') + 1] == 'b968826d'
    (tmp_path / 'run').mkdir()
    with pytest.raises(SystemExit, match='without a manifest'):
        c.task_argv(args, 'hw.json', None)
    (tmp_path / 'run' / 'manifest.json').write_text(json.dumps(dict(status='interrupted')))
    assert c.task_argv(args, 'hw.json', None)[2:] == ['resume', '--out', str(tmp_path / 'run'), '--url', 'http://127.0.0.1:8001']
    (tmp_path / 'run' / 'manifest.json').write_text(json.dumps(dict(status='complete')))
    assert c.task_argv(args, 'hw.json', 99.) is None
    calibrate = c.parse_args(['--task', 'calibrate', '--out', str(tmp_path / 'cal'), '--session-dir', 'x', '--', '--seed', '3'])
    assert c.task_argv(calibrate, 'hw.json', 99.)[2:] == ['--seed', '3', '--url', 'http://127.0.0.1:8001', '--model', 'm',
                                                          '--hardware-json', 'hw.json', '--output', str(tmp_path / 'cal')]
    (tmp_path / 'cal').mkdir()
    with pytest.raises(SystemExit, match='never resumed or overwritten'):
        c.task_argv(calibrate, 'hw.json', None)


def test_sigterm_is_forwarded_to_the_harness():
    code = 'import signal, sys, time\nsignal.signal(signal.SIGTERM, lambda *a: sys.exit(143))\ntime.sleep(60)'
    threading.Timer(1., lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    started = time.time()
    assert c.run_forwarding([sys.executable, '-c', code]) == 143
    assert time.time() - started < 30
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL or callable(signal.getsignal(signal.SIGTERM))


class InProcess:
    """Stands in for the harness subprocess: runs 15_matched_real_answers in this process, with the test tokenizer."""
    def __init__(self, argv):
        self.argv = argv

    def wait(self):
        try:
            m.main(self.argv[2:])
            return 0
        except SystemExit as stop:
            return stop.code if isinstance(stop.code, int) else 1

    def send_signal(self, signum):
        pass


def test_sessions_start_then_resume_then_find_the_run_complete(fake_server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(m, 'load_tokenizer', lambda *a: Tokenizer())
    common = run_inputs(tmp_path, fake_server)
    for flag in ('--url', '--hardware-json'):  # the session supplies these
        i = common.index(flag)
        del common[i:i + 2]
    log = tmp_path / 'server.log'
    log.write_text(LOG)
    out = tmp_path / 'run'
    base = ['--task', 'matched', '--out', str(out), '--url', fake_server, '--model', 'fake', '--server-log', str(log),
            '--expect-kv-tokens', '55664', '--server-command', 'vllm serve X --enable-prefix-caching', '--ready-timeout', '30']
    gpu = lambda: dict(gpu_model='NVIDIA RTX A6000', gpu_memory='49140 MiB', driver='575.57.08', gpu_count=1)
    # First session: the job ends almost at once, so no cell starts before the deadline.
    code = c.main(base + ['--session-dir', str(tmp_path / 's1'), '--end-epoch', str(time.time() + 1), '--margin-s', '0', '--'] + common,
                  popen=InProcess, gpu=gpu)
    assert code == 0 and json.loads((out / 'manifest.json').read_text())['status'] == 'partial_deadline'
    hardware = json.loads((tmp_path / 's1' / 'hardware.json').read_text())
    assert hardware['gpu_model'] == 'NVIDIA RTX A6000' and hardware['kv_cache_tokens'] == 55664 and hardware['prefix_caching_enabled']
    assert json.loads((out / 'manifest.json').read_text())['hardware_user_supplied'] == hardware
    # Second session resumes the same run to completion; the task arguments are not needed again.
    assert c.main(base + ['--session-dir', str(tmp_path / 's2')], popen=InProcess, gpu=gpu, end_of_job=lambda job: None) == 0
    manifest = json.loads((out / 'manifest.json').read_text())
    assert manifest['status'] == 'complete' and [s['kind'] for s in manifest['segments']] == ['start', 'resume']
    assert json.loads((tmp_path / 's2' / 'session.json').read_text())['command'][2] == 'resume'
    # Third session has nothing to do and says so.
    assert c.main(base + ['--session-dir', str(tmp_path / 's3')], popen=InProcess, gpu=gpu) == 0
    assert json.loads((tmp_path / 's3' / 'session.json').read_text())['command'] is None
    with pytest.raises(FileExistsError):
        c.main(base + ['--session-dir', str(tmp_path / 's3')], popen=InProcess, gpu=gpu)


def test_a_different_kv_cache_size_stops_the_session(fake_server, tmp_path):  # noqa: F811
    log = tmp_path / 'server.log'
    log.write_text(LOG.replace('55,664', '60,288'))
    with pytest.raises(SystemExit, match='60288 KV cache tokens, expected 55664'):
        c.main(['--task', 'matched', '--out', str(tmp_path / 'run'), '--session-dir', str(tmp_path / 's'), '--url', fake_server,
                '--server-log', str(log), '--expect-kv-tokens', '55664'], popen=InProcess, gpu=dict)
    assert not (tmp_path / 'run').exists()
    log.write_text(LOG)
    with pytest.raises(SystemExit, match="GPU is 'NVIDIA L40S', expected 'RTX A6000'"):
        c.main(['--task', 'matched', '--out', str(tmp_path / 'run'), '--session-dir', str(tmp_path / 's2'), '--url', fake_server,
                '--server-log', str(log), '--expect-kv-tokens', '55664', '--expect-gpu', 'RTX A6000'],
               popen=InProcess, gpu=lambda: dict(gpu_model='NVIDIA L40S'))
    assert not (tmp_path / 'run').exists()


def test_gpu_record_reads_name_memory_driver_and_uuid():
    line = 'NVIDIA RTX A6000, 49140 MiB, 575.57.08, GPU-1234\n'
    assert c.gpu_record(run=lambda *a, **k: line) == dict(gpu_model='NVIDIA RTX A6000', gpu_memory='49140 MiB', driver='575.57.08',
                                                          gpu_uuid='GPU-1234', gpu_count=1)
    assert c.gpu_record(run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError())) == {}
