"""Sample Linux CPU accounting for the local replay client, API server and engine."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import threading
import time


def process_sample(pid):
    proc = Path('/proc') / str(pid)
    # The parenthesized comm field may itself contain a space or a closing parenthesis.
    stat = (proc/'stat').read_text().rsplit(')', 1)[1].split()
    runtime, wait, slices = map(int, (proc/'schedstat').read_text().split())
    return dict(user_ticks=int(stat[11]), system_ticks=int(stat[12]), threads=int(stat[17]),
                main_runtime_ns=runtime, main_runqueue_wait_ns=wait, main_slices=slices)


@contextmanager
def sample_host(server_log, output, monitor_start):
    log = server_log.read_text()
    pids = {'client': os.getpid()}
    for role in ('APIServer', 'EngineCore'):
        matches = set(re.findall(r'\(' + role + r' pid=(\d+)\)', log))
        if len(matches) != 1:
            raise ValueError(f'Expected one {role} PID in the server startup log, found {matches}')
        pids[role] = int(matches.pop())
    wall_ns = time.time_ns()
    mono_ns = time.monotonic_ns()
    meta = dict(pids=pids, hostname=socket.gethostname(), clock_ticks_per_s=os.sysconf('SC_CLK_TCK'),
                monitor_start_monotonic_s=monitor_start, wall_ns=wall_ns, monotonic_ns=mono_ns,
                cpus_allowed=sorted(os.sched_getaffinity(0)), sampling_interval_s=0.5)
    (output/'host-clock.json').write_text(json.dumps(meta, indent=2) + '\n')
    stop = threading.Event()
    errors = []
    with (output/'host-cpu.jsonl').open('w') as stream:
        def record():
            row = dict(at_s=time.monotonic()-monitor_start, wall_ns=time.time_ns(),
                       processes={name:process_sample(pid) for name,pid in pids.items()})
            stream.write(json.dumps(row, separators=(',', ':')) + '\n')

        def sample():
            try:
                while not stop.wait(0.5):
                    record()
            except Exception as exc:
                errors.append(exc)

        record()
        thread = threading.Thread(target=sample, name='serving-host-cpu', daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
        if errors:
            raise RuntimeError('Host CPU sampler ended before replay finished') from errors[0]
