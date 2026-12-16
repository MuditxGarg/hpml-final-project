"""Control flow of cluster/gcp_vm_session.sh, run locally with stand-ins.

The metadata server, nvidia-smi, git, gcloud, vllm and shutdown are replaced by small scripts, and cluster_job.py by a
recorder. cluster_job.py itself is covered by test_cluster_job.py. These tests check the order of the steps, the
arguments each step gets, what a restart keeps or repeats, and that the VM always syncs and powers off."""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / 'cluster' / 'gcp_vm_session.sh'
REVISION = '70d244cc86ccca08cf5af4e1e306ecf908b1ad5e'

RECORDER = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
task, out = argv[argv.index('--task') + 1], Path(argv[argv.index('--out') + 1])
with open(os.environ['STUB_CALLS'], 'a') as f:
    f.write(json.dumps(argv) + '\n')
if task == 'calibrate':
    if os.environ.get('STUB_CALIBRATION') == 'fail':
        sys.exit(3)
    out.mkdir(parents=True)
    (out / 'calibration.json').write_text(json.dumps(dict(status='complete')))
else:
    out.mkdir(parents=True, exist_ok=True)
    (out / 'manifest.json').write_text(json.dumps(dict(status='complete')))
'''

STUBS = {
    'nvidia-smi': 'echo "NVIDIA L4, 23034 MiB, 570.00, 72.00 W"',
    'git': 'exit 0',
    'gcloud': 'echo "gcloud $*" >> "$STUB_LOG"',
    'vllm': 'exec sleep 600',
    'shutdown': 'echo "shutdown $*" >> "$STUB_LOG"',
    'curl': 'echo "curl $*" >> "$STUB_LOG"; exit 1',
}


def setup_vm(tmp_path, task='calibrate+matched'):
    root, md, bin_dir = tmp_path / 'opt', tmp_path / 'md', tmp_path / 'bin'
    pipeline = root / 'repo' / 'tcr_pipeline_full' / 'tcr_pipeline'
    for d in (root / 'repo' / '.git', root / 'repo' / 'cluster', pipeline, root / 'venv' / 'bin', md, bin_dir):
        d.mkdir(parents=True, exist_ok=True)
    (pipeline / 'cluster_job.py').write_text(RECORDER)
    (root / 'venv' / '.complete').touch()
    os.symlink(shutil.which('python3'), root / 'venv' / 'bin' / 'python')
    snapshot = root / 'hf' / 'hub' / 'models--Qwen--Qwen3-1.7B' / 'snapshots' / REVISION
    snapshot.mkdir(parents=True)
    (snapshot / 'config.json').write_text('{}')
    digest = hashlib.sha256(b'{}').hexdigest()
    (root / 'repo' / 'cluster' / 'model-files.sha256').write_text(f'{digest}  config.json\n')
    for name, body in STUBS.items():
        path = bin_dir / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)
    keys = {'latte-commit': 'abc1234', 'latte-task': task, 'latte-out': 'l4', 'latte-bucket': 'bucket',
            'latte-end-epoch': '1999999999', 'latte-host': 'GCP g2-standard-8, 1x L4', 'latte-kv-bytes': '6384689000',
            'latte-expect-kv': '55664', 'latte-expect-gpu': 'L4',
            'latte-cal-args': '--seed\n1042\n--fractions\n0.3\n0.5\n', 'latte-args': '--seeds\n20261301\n--actions\n1:0\n4:0\n'}
    for key, value in keys.items():
        (md / key).write_text(value)
    env = dict(os.environ, LATTE_ROOT=str(root), LATTE_MD_DIR=str(md), PATH=f'{bin_dir}:{os.environ["PATH"]}',
               STUB_CALLS=str(tmp_path / 'calls.jsonl'), STUB_LOG=str(tmp_path / 'stub.log'))
    return root, env


def boot(tmp_path, env):
    subprocess.run(['bash', str(SCRIPT)], env=env, check=True, timeout=120)
    calls_file = tmp_path / 'calls.jsonl'
    calls = [json.loads(line) for line in calls_file.read_text().splitlines()] if calls_file.exists() else []
    calls_file.unlink(missing_ok=True)
    stub_log = (tmp_path / 'stub.log').read_text()
    (tmp_path / 'stub.log').unlink()
    return calls, stub_log


def option(argv, name):
    return argv[argv.index(name) + 1]


def test_first_boot_calibrates_then_runs_the_matched_cells_on_that_calibration(tmp_path):
    root, env = setup_vm(tmp_path)
    calls, stub_log = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == ['calibrate', 'matched']
    calibrate, matched = calls
    cal = root / 'runs' / 'l4-calibration'
    assert option(calibrate, '--out') == str(cal)
    assert calibrate[calibrate.index('--') + 1:] == ['--seed', '1042', '--fractions', '0.3', '0.5']
    assert option(matched, '--out') == str(root / 'runs' / 'l4-matched')
    assert matched[matched.index('--') + 1:] == ['--seeds', '20261301', '--actions', '1:0', '4:0',
                                                 '--calibration', str(cal / 'calibration.json')]
    for argv in calls:
        assert option(argv, '--end-epoch') == '1999999999' and option(argv, '--margin-s') == '0'
        assert option(argv, '--expect-kv-tokens') == '55664' and option(argv, '--expect-gpu') == 'L4'
        assert '--kv-cache-memory-bytes 6384689000' in option(argv, '--server-command')
    assert 'gcloud storage rsync --recursive gs://bucket/inputs' in stub_log
    assert f'gcloud storage rsync --recursive {root}/runs gs://bucket/runs/l4/runs' in stub_log
    assert stub_log.rstrip().endswith('shutdown -h now') and 'curl' not in stub_log


def test_a_restart_keeps_a_finished_calibration_and_only_resumes_the_matched_run(tmp_path):
    root, env = setup_vm(tmp_path)
    boot(tmp_path, env)
    calls, stub_log = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == ['matched']
    assert 'CALIBRATION_KEPT' in (root / 'startup.log').read_text()
    assert 'shutdown -h now' in stub_log


def test_an_unfinished_calibration_is_set_aside_and_repeated(tmp_path):
    root, env = setup_vm(tmp_path)
    cal = root / 'runs' / 'l4-calibration'
    cal.mkdir(parents=True)
    (cal / 'calibration.json').write_text(json.dumps(dict(status='running')))
    calls, _ = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == ['calibrate', 'matched']
    set_aside = [p.name for p in (root / 'runs').iterdir() if p.name.startswith('l4-calibration.unfinished-')]
    assert len(set_aside) == 1
    assert json.loads((cal / 'calibration.json').read_text())['status'] == 'complete'


def test_a_failed_calibration_skips_the_matched_run_and_still_syncs_and_powers_off(tmp_path):
    root, env = setup_vm(tmp_path)
    env['STUB_CALIBRATION'] = 'fail'
    calls, stub_log = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == ['calibrate']
    assert 'SESSION_FAILED' in (root / 'startup.log').read_text()
    assert 'gcloud storage rsync --recursive' in stub_log and stub_log.rstrip().endswith('shutdown -h now')


@pytest.mark.parametrize('task,expected', [('matched', ['matched']), ('calibrate', ['calibrate'])])
def test_single_step_tasks_run_only_their_step(tmp_path, task, expected):
    root, env = setup_vm(tmp_path, task)
    calls, _ = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == expected
    if task == 'matched':
        assert '--calibration' not in calls[0]


def test_an_unknown_task_powers_off_without_running_anything(tmp_path):
    root, env = setup_vm(tmp_path, 'train')
    calls, stub_log = boot(tmp_path, env)
    assert calls == [] and 'unknown latte-task' in (root / 'startup.log').read_text()
    assert 'shutdown -h now' in stub_log


def test_another_model_uses_its_own_cache_hash_list_and_server_command(tmp_path):
    root, env = setup_vm(tmp_path)
    md = tmp_path / 'md'
    (md / 'latte-model').write_text('Qwen/Qwen3-8B')
    (md / 'latte-revision').write_text('b968826d9c46dd6066d109eabc6255188de91218')
    (md / 'latte-model-files').write_text('model-files-qwen3-8b.sha256')
    snapshot = root / 'hf' / 'hub' / 'models--Qwen--Qwen3-8B' / 'snapshots' / 'b968826d9c46dd6066d109eabc6255188de91218'
    snapshot.mkdir(parents=True)
    (snapshot / 'config.json').write_text('{"8b": 1}')
    digest = hashlib.sha256(b'{"8b": 1}').hexdigest()
    (root / 'repo' / 'cluster' / 'model-files-qwen3-8b.sha256').write_text(f'{digest}  config.json\n')
    calls, stub_log = boot(tmp_path, env)
    assert [option(c, '--task') for c in calls] == ['calibrate', 'matched']
    for argv in calls:
        command = option(argv, '--server-command')
        assert 'vllm serve Qwen/Qwen3-8B --revision b968826d9c46dd6066d109eabc6255188de91218' in command
        assert option(argv, '--model-name') == 'Qwen/Qwen3-8B'
        assert option(argv, '--model-revision') == 'b968826d9c46dd6066d109eabc6255188de91218'
    assert (root / 'hf' / 'hub' / 'models--Qwen--Qwen3-8B' / 'refs' / 'main').read_text() == 'b968826d9c46dd6066d109eabc6255188de91218'
    assert 'curl' not in stub_log


def test_without_model_metadata_the_pinned_small_model_is_served(tmp_path):
    root, env = setup_vm(tmp_path)
    calls, _ = boot(tmp_path, env)
    assert all(f'vllm serve Qwen/Qwen3-1.7B --revision {REVISION}' in option(c, '--server-command') for c in calls)


def test_the_8b_hash_list_pins_every_model_file():
    names = [line.split()[1] for line in (SCRIPT.parent / 'model-files-qwen3-8b.sha256').read_text().splitlines()]
    assert {f'model-0000{i}-of-00005.safetensors' for i in range(1, 6)} <= set(names)
    assert {'config.json', 'tokenizer.json', 'tokenizer_config.json', 'model.safetensors.index.json'} <= set(names)


def test_a_repository_bundle_replaces_github(tmp_path):
    root, env = setup_vm(tmp_path, task='matched')
    (tmp_path / 'bin' / 'git').write_text('#!/bin/bash\necho "git $*" >> "$STUB_LOG"\n')
    (tmp_path / 'md' / 'latte-repo-bundle').write_text('gs://bucket/code/repo.bundle')
    calls, stub_log = boot(tmp_path, env)
    assert f'gcloud storage cp gs://bucket/code/repo.bundle {root}/repo.bundle' in stub_log
    assert f'fetch -q {root}/repo.bundle' in stub_log
    assert 'github.com' not in stub_log and 'fetch -q origin' not in stub_log
    assert [option(c, '--task') for c in calls] == ['matched']


def test_arms_start_one_server_per_request_limit(tmp_path):
    root, env = setup_vm(tmp_path, task='matched')
    (tmp_path / 'md' / 'latte-args').write_text('--actions\n1:0\n')
    (tmp_path / 'md' / 'latte-arms').write_text('128 7\n64 7\n')
    calls, stub_log = boot(tmp_path, env)
    assert [Path(c[c.index('--out') + 1]).name for c in calls] == ['l4-s128-seed7-matched', 'l4-s64-seed7-matched']
    assert [c[c.index('--server-command') + 1].split('--max-num-seqs ')[1].split()[0] for c in calls] == ['128', '64']
    assert all(c[-2:] == ['--seeds', '7'] for c in calls)
    assert 'shutdown -h now' in stub_log
    log = (root / 'startup.log').read_text()
    assert 'ARMS_DONE l4' in log
    again, _ = boot(tmp_path, env)  # a restart keeps finished arms
    assert again == []
