"""One batch-job session on a cluster or cloud GPU: wait for the model server, record the machine, run or resume.

The batch script (cluster/latte_job.sbatch) installs the pinned environment and starts the server; this
module does everything after that, so it can be tested against the fake server:

  1. wait until the server answers /health; fail at once if its process exits
  2. read the KV cache size from the server log and refuse to continue if it differs from --expect-kv-tokens,
     or if the GPU is not the one named by --expect-gpu
  3. write a hardware record for this session (GPU, driver, node, versions, server command, KV tokens)
  4. pick the task:
       calibrate  13_sustained_calibration.py into a new --out (a calibration is never resumed or overwritten)
       matched    15_matched_real_answers.py `run` into a new --out, or `resume` when --out already holds a run;
                  nothing is done when that run is already complete
  5. run it with a deadline taken from the job's end time minus --margin-s, and forward SIGTERM and SIGINT to it,
     so a job limit or a spot shutdown stops the harness the same way as on the laptop

Arguments after `--` are passed to the task unchanged (inputs, seeds, actions, schedules, ...). See docs/cluster-runs.md.
"""
import argparse
import datetime
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
KV_LINE = re.compile(r'GPU KV cache size: ([\d,]+) tokens')
SCRIPTS = dict(calibrate='13_sustained_calibration.py', matched='15_matched_real_answers.py')


def wait_ready(url, pid=None, timeout=900, poll=2.0, clock=time.time, sleep=time.sleep):
    """Block until GET /health answers 200. Raises if the server process exits or the timeout passes."""
    limit = clock() + timeout
    while clock() < limit:
        if pid is not None:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                raise SystemExit(f'model server (pid {pid}) exited before it was ready; see its log')
        try:
            with urllib.request.urlopen(url.rstrip('/') + '/health', timeout=5) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        sleep(poll)
    raise SystemExit(f'model server at {url} not ready within {timeout:.0f} s')


def kv_tokens(log_text):
    """KV cache size in tokens from a vLLM log, or None when the line is missing. The last value wins."""
    found = KV_LINE.findall(log_text)
    return int(found[-1].replace(',', '')) if found else None


def slurm_end_epoch(job_id, run=subprocess.check_output):
    """End time of a Slurm job as a Unix time, from squeue (local time, ISO format). None when unknown."""
    try:
        text = run(['squeue', '-h', '-j', str(job_id), '-o', '%e'], text=True, timeout=30).strip()
        return datetime.datetime.fromisoformat(text).timestamp()
    except Exception:
        return None


def deadline(args, env=os.environ, end_of_job=slurm_end_epoch):
    """The time after which the harness must not start new work: an explicit --end-epoch, else the Slurm job end."""
    end = args.end_epoch
    if end is None and env.get('SLURM_JOB_ID'):
        end = end_of_job(env['SLURM_JOB_ID'])
    return None if end is None else end - args.margin_s


def gpu_record(run=subprocess.check_output):
    """GPU name, memory and driver from nvidia-smi; an empty dict when it is not available."""
    try:
        line = run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version,uuid', '--format=csv,noheader'], text=True, timeout=30)
        rows = [[x.strip() for x in row.split(',')] for row in line.strip().splitlines()]
        return dict(gpu_model=rows[0][0], gpu_memory=rows[0][1], driver=rows[0][2], gpu_uuid=rows[0][3], gpu_count=len(rows))
    except Exception:
        return {}


def versions():
    found = {}
    for name in ('vllm', 'torch', 'transformers'):
        try:
            from importlib.metadata import version
            found[name + '_version'] = version(name)
        except Exception:
            found[name + '_version'] = None
    return found


def hardware(args, kv, gpu=gpu_record, env=os.environ):
    record = dict(gpu_count=None)
    record.update(gpu())
    record.update(host=args.host or socket.gethostname(), node=socket.gethostname(), slurm_job_id=env.get('SLURM_JOB_ID'), **versions(),
                  model=args.model_name, model_revision=args.model_revision, tokenizer_revision=args.model_revision,
                  server_command=args.server_command, kv_cache_tokens=kv,
                  prefix_caching_enabled='--enable-prefix-caching' in (args.server_command or ''), other_clients='none')
    record.update(json.loads(Path(args.hardware_extra).read_text()) if args.hardware_extra else {})
    return record


def task_argv(args, hardware_path, stop_at):
    """The command for this session, or None when the run is already complete."""
    out = Path(args.out)
    script = [sys.executable, str(HERE / SCRIPTS[args.task])]
    extra = list(args.task_args)
    if args.task == 'calibrate':
        if out.exists():
            raise SystemExit(f'{out} exists: a calibration is never resumed or overwritten; use a new --out')
        return script + extra + ['--url', args.url, '--model', args.model, '--hardware-json', str(hardware_path), '--output', str(out)]
    manifest = out / 'manifest.json'
    when = [] if stop_at is None else ['--deadline-epoch', f'{stop_at:.0f}']
    if manifest.exists():
        if json.loads(manifest.read_text()).get('status') == 'complete':
            return None
        return script + ['resume', '--out', str(out), '--url', args.url] + when
    if out.exists():
        raise SystemExit(f'{out} exists without a manifest; refusing to write into it')
    return (script + ['run'] + extra + ['--url', args.url, '--model', args.model, '--tokenizer', args.model_name,
            '--tokenizer-revision', args.model_revision, '--hardware-json', str(hardware_path), '--out', str(out)] + when)


def run_forwarding(argv, popen=subprocess.Popen):
    """Run the harness and pass SIGTERM and SIGINT on to it, so it records the stop before this process exits."""
    child = popen(argv)
    received = []

    def forward(signum, frame):
        received.append(signum)
        try:
            child.send_signal(signum)
        except ProcessLookupError:
            pass
    old = {s: signal.signal(s, forward) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        code = child.wait()
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)
    return 143 if received and code == 0 else code


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--task', choices=sorted(SCRIPTS), required=True)
    p.add_argument('--out', required=True, help='run or calibration directory; a matched run here is resumed')
    p.add_argument('--session-dir', required=True, help='new directory for this session: hardware record and session log')
    p.add_argument('--url', default='http://127.0.0.1:8001')
    p.add_argument('--model', default='m', help='served model name')
    p.add_argument('--server-pid', type=int, default=None)
    p.add_argument('--server-log', default=None, help='vLLM log, read for the KV cache size')
    p.add_argument('--server-command', default=None, help='the exact server command, recorded')
    p.add_argument('--expect-kv-tokens', type=int, default=None, help='refuse to run when the server reports a different KV cache size')
    p.add_argument('--expect-gpu', default=None, help='refuse to run unless the GPU name contains this text, for example "RTX A6000"')
    p.add_argument('--ready-timeout', type=float, default=900)
    p.add_argument('--end-epoch', type=float, default=None, help='end of the job; default: the Slurm job end time')
    p.add_argument('--margin-s', type=float, default=600, help='stop starting new cells this long before the end of the job')
    p.add_argument('--host', default=None, help='machine description for the hardware record')
    p.add_argument('--model-name', default='Qwen/Qwen3-1.7B')
    p.add_argument('--model-revision', default='70d244cc86ccca08cf5af4e1e306ecf908b1ad5e')
    p.add_argument('--hardware-extra', default=None, help='JSON file merged into the hardware record (provenance notes)')
    p.add_argument('task_args', nargs=argparse.REMAINDER, help='after --: arguments for the task')
    args = p.parse_args(argv)
    if args.task_args[:1] == ['--']:
        args.task_args = args.task_args[1:]
    return args


def main(argv=None, popen=subprocess.Popen, gpu=gpu_record, end_of_job=slurm_end_epoch):
    args = parse_args(argv)
    session = Path(args.session_dir)
    session.mkdir(parents=True, exist_ok=False)
    wait_ready(args.url, args.server_pid, args.ready_timeout)
    kv = kv_tokens(Path(args.server_log).read_text(errors='replace')) if args.server_log else None
    if args.expect_kv_tokens is not None and kv != args.expect_kv_tokens:
        raise SystemExit(f'server reports {kv} KV cache tokens, expected {args.expect_kv_tokens}; not running')
    record = hardware(args, kv, gpu)
    if args.expect_gpu is not None and args.expect_gpu not in (record.get('gpu_model') or ''):
        raise SystemExit(f'GPU is {record.get("gpu_model")!r}, expected {args.expect_gpu!r}; not running')
    hardware_path = session / 'hardware.json'
    hardware_path.write_text(json.dumps(record, indent=2))
    stop_at = deadline(args, end_of_job=end_of_job)
    argv_task = task_argv(args, hardware_path, stop_at)
    log = dict(started_unix_s=time.time(), task=args.task, out=str(Path(args.out).resolve()), deadline_epoch=stop_at,
               kv_cache_tokens=kv, command=argv_task)
    (session / 'session.json').write_text(json.dumps(log, indent=2))
    if argv_task is None:
        print(f'SESSION nothing to do: {args.out} is complete', flush=True)
        return 0
    print('SESSION ' + ' '.join(argv_task), flush=True)
    code = run_forwarding(argv_task, popen)
    log.update(finished_unix_s=time.time(), exit_code=code)
    (session / 'session.json').write_text(json.dumps(log, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
