"""Run feature recovery, fresh calibration and a frozen-policy changing-load pilot.

Requires one allocated GPU and a prepared assets directory containing gpu-env/,
hf-cache/ and math500.json. Downloads and package installation happen beforehand.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

REVISION = '70d244cc86ccca08cf5af4e1e306ecf908b1ad5e'
MODEL = 'Qwen/Qwen3-1.7B'


def gpu_hardware(gpu):
    # PyTorch can expose a bare UUID; NVML and nvidia-smi expect NVIDIA's prefix.
    gpu_uuid = str(gpu.uuid)
    if not gpu_uuid.startswith(('GPU-', 'MIG-')):
        gpu_uuid = 'GPU-' + gpu_uuid
    return dict(gpu=gpu.name, uuid=gpu_uuid, memory_bytes=gpu.total_memory,
                hostname=socket.gethostname(), driver=subprocess.check_output(
                    ['nvidia-smi', '--id=' + gpu_uuid, '--query-gpu=driver_version', '--format=csv,noheader'],
                    text=True).strip(), dtype='bfloat16', model=MODEL, model_revision=REVISION,
                kv_cache_tokens_requested=55664, kv_cache_memory_bytes=6383992832,
                cuda_visible_devices=os.environ.get('CUDA_VISIBLE_DEVICES'), slurm_job_id=os.environ.get('SLURM_JOB_ID'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--questions', type=int, default=50)
    parser.add_argument('--seeds', type=int, nargs='+', default=[20261202])
    parser.add_argument('--schedules', nargs='+', choices=['step', 'square'], default=['step'])
    parser.add_argument('--wall-seconds', type=int, default=7200)
    args = parser.parse_args(argv)
    repo, assets, out = (path.resolve() for path in (args.repo, args.assets, args.output))
    pipeline = repo / 'tcr_pipeline_full/tcr_pipeline'
    python = assets / 'gpu-env/bin/python'
    cpu_python = repo / '.venv/bin/python'
    for path in (python, cpu_python, assets / 'math500.json'):
        if not path.exists():
            parser.error(f'Missing prerequisite: {path}')
    if not 1 <= args.questions < 500 or args.wall_seconds <= 300:
        parser.error('Need 1..499 questions and more than 300 wall seconds')
    out.mkdir(parents=True, exist_ok=False)
    source = out / 'source'
    source.mkdir()
    for path in pipeline.glob('*.py'):
        shutil.copy2(path, source / path.name)
    shutil.copy2(__file__, out / 'run_dynamic_load.py')
    policy_source = repo / 'docs/results/2026-11-22-controller-150q-three-seeds-4080/policy/policies.json'
    shutil.copy2(policy_source, out / 'policies.json')
    started = time.time()
    deadline = started + args.wall_seconds - 120
    env = dict(os.environ, HF_HOME=str(assets / 'hf-cache'), HF_HUB_OFFLINE='1',
               HF_DATASETS_OFFLINE='1', TOKENIZERS_PARALLELISM='false', PYTHONUNBUFFERED='1',
               OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='2', VLLM_NO_USAGE_STATS='1', DO_NOT_TRACK='1',
               VLLM_USE_FLASHINFER_SAMPLER='0')
    env['PATH'] = str(python.parent) + os.pathsep + env.get('PATH', '')
    manifest = dict(status='running', started_unix_s=started, deadline_epoch=deadline,
                    slurm_job_id=os.environ.get('SLURM_JOB_ID'), configuration={
                        k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
                    source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip(),
                    source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.glob('*.py')},
                    policy_source=str(policy_source), policy_sha256=hashlib.sha256(policy_source.read_bytes()).hexdigest(),
                    policy_note='Frozen RTX4080 thresholds and mixture shares transferred unchanged; no outcome-based tuning.',
                    limitations=['Single-machine pilot; intervals resample questions, not seeds.',
                                 'Synthetic background; real scored target answers.',
                                 'GPU time attributed by generated-token share.',
                                 'Only complete matched blocks are scored.'], stages=[])
    active = []

    def save():
        temporary = out / '.execution.json.tmp'
        temporary.write_text(json.dumps(manifest, indent=2) + '\n')
        temporary.replace(out / 'execution.json')

    def stop(process):
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                process.wait()
                return
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()

    def run(name, command, max_seconds=None):
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError('Experiment wall-time budget exhausted')
        record = dict(name=name, command=[str(x) for x in command], started_unix_s=time.time())
        manifest['stages'].append(record)
        save()
        print(f'STAGE {name}', flush=True)
        with (out / f'{name}.log').open('w') as log:
            process = subprocess.Popen(record['command'], stdout=log, stderr=subprocess.STDOUT,
                                       env=env, cwd=repo, start_new_session=True)
            active.append(process)
            try:
                code = process.wait(timeout=min(remaining, max_seconds or remaining))
            finally:
                stop(process)
                active.remove(process)
                record.update(finished_unix_s=time.time(), exit_code=process.returncode)
                save()
        if code:
            raise RuntimeError(f'{name} exited {code}; see {out / (name + ".log")}')

    previous = signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(143))
    save()
    try:
        import torch
        if torch.cuda.device_count() != 1:
            raise RuntimeError('Exactly one Slurm-assigned CUDA GPU is required')
        gpu = torch.cuda.get_device_properties(0)
        hardware = gpu_hardware(gpu)
        env['LATTE_GPU_UUID'] = hardware['uuid']
        (out / 'hardware.json').write_text(json.dumps(hardware, indent=2) + '\n')
        run('environment', [python, '-m', 'pip', 'freeze'])
        run('features', [python, source / 'colab_recover_features.py', '--output', out / 'features',
                         '--dataset-json', assets / 'math500.json', '--revision', REVISION,
                         '--archive', out / 'features.zip'], 1800)
        # Probe fitting uses CPU only and finishes before the latency experiment begins.
        run('probe-evaluation', [cpu_python, source / '09_evaluate.py', '--run', pipeline / 'tcr_results/main',
                                 '--hidden', out / 'features/hidden.npz', '--require-hidden',
                                 '--output', out / 'probe-evaluation'])
        run('prepare', [python, source / '15_matched_real_answers.py', 'prepare',
                        '--prompts', out / 'features/prompts.json', '--labels', pipeline / 'tcr_results/main/rollouts_v2',
                        '--out', out / 'cohort', '--questions', args.questions, '--seed', 20261201, '--proportional'])
        chosen = {q['id'] for q in json.loads((out / 'cohort/plan.json').read_text())['questions']}
        prompts = json.loads((out / 'features/prompts.json').read_text())
        (out / 'background-prompts.json').write_text(json.dumps([p for p in prompts if p['id'] not in chosen]))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        url = f'http://127.0.0.1:{port}'
        server_command = [str(assets / 'gpu-env/bin/vllm'), 'serve', MODEL, '--revision', REVISION,
                          '--tokenizer-revision', REVISION, '--dtype', 'bfloat16', '--max-model-len', '5120',
                          '--max-num-seqs', '128', '--kv-cache-memory-bytes', '6383992832', '--block-size', '16',
                          '--served-model-name', 'm', '--host', '127.0.0.1', '--port', str(port),
                          '--enable-prefix-caching', '--seed', '20261104']
        manifest['server_command'] = server_command
        save()
        with (out / 'server.log').open('w') as log:
            server = subprocess.Popen(server_command, stdout=log, stderr=subprocess.STDOUT, env=env,
                                      cwd=repo, start_new_session=True)
        active.append(server)
        ready_deadline = min(time.time() + 900, deadline)
        while time.time() < ready_deadline:
            if server.poll() is not None:
                raise RuntimeError(f'vLLM exited {server.returncode}; see server.log')
            try:
                with urllib.request.urlopen(url + '/health', timeout=2) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(2)
        else:
            raise TimeoutError('vLLM did not become ready within its setup budget')
        run('calibration', [python, source / '13_sustained_calibration.py', '--url', url, '--model', 'm',
                            '--lengths', pipeline / 'tcr_results/main/lengths_v2.json',
                            '--prompts', out / 'background-prompts.json', '--hardware-json', out / 'hardware.json',
                            '--reference-budget', 1024, '--seed', 20261201,
                            '--output', out / 'calibration'])
        calibration = json.loads((out / 'calibration/calibration.json').read_text())
        # Four square phases per cell, defined from frozen rates before any policy outcome.
        phase_seconds = args.questions / (.05 * calibration['contended_rate_rps']) / 4
        run('matched', [python, source / '15_matched_real_answers.py', 'run', '--url', url, '--model', 'm',
                        '--plan', out / 'cohort/plan.json', '--calibration', out / 'calibration/calibration.json',
                        '--lengths', pipeline / 'tcr_results/main/lengths_v2.json', '--prompts', out / 'features/prompts.json',
                        '--hardware-json', out / 'hardware.json', '--out', out / 'matched',
                        '--actions', '1:0', '4:0', '1:2048', '--policies', out / 'policies.json',
                        '--seeds', *args.seeds, '--schedules', *args.schedules, '--phase-s', phase_seconds,
                        '--deadline-epoch', deadline - 120])
        stop(server)
        active.remove(server)
        matched = json.loads((out / 'matched/manifest.json').read_text())
        manifest['matched_status'] = matched['status']
        if matched['completed']:
            run('score', [python, source / '15_matched_real_answers.py', 'score',
                          '--out', out / 'matched', '--gold', out / 'cohort/gold.json'])
            run('report', [cpu_python, source / '16_make_baseline_report.py', '--calibration', out / 'calibration',
                           '--matched', out / 'matched', '--hardware', gpu.name,
                           '--title', 'Changing-load frozen-policy pilot', '--output', out / 'report'])
        manifest['status'] = 'complete' if matched['status'] == 'complete' else 'partial_deadline'
    except BaseException as exc:
        manifest.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        for process in reversed(active):
            stop(process)
        signal.signal(signal.SIGTERM, previous)
        manifest['finished_unix_s'] = time.time()
        save()
        print(f'EXPERIMENT {manifest["status"]}: {out}', flush=True)


if __name__ == '__main__':
    main()
