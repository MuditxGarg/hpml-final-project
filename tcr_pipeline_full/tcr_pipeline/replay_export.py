"""Export logged matched cells for the replay demo (demo/replay.html). Numbers only: no question text, no model output.

For each GPU run, one seed and both rates, and for each entry (fixed actions and policies):
  series      server samples every `--step` seconds: KV-cache usage, running and waiting requests, preemptions so far
  jobs        target jobs: arrival, latency, on time (within the loose target), answer correct, correct within the loose
              target (as scored), the action
              taken and, for a policy, its reason and the KV reading it decided on
  background  per 10 s bin of arrival: background requests sent, those that missed the loose target and those that missed the tight one
  summary     correct within loose and per GPU-second of the entry over all seeds of the run, from summary.json

    python replay_export.py --run "A100" RUN_DIR [--run NAME DIR ...] [--cross-gpu cross-gpu.json] --output demo/data/replay-data.js
The output is a script that sets window.LATTE_REPLAY, so the page works when opened from disk.
"""
import argparse
import json
from pathlib import Path

ENTRIES = ('1:0', '4:0', '1:2048', 'kv-ladder')
KV, RUNNING, WAITING, PREEMPT = ('vllm:kv_cache_usage_perc', 'vllm:num_requests_running', 'vllm:num_requests_waiting',
                                 'vllm:num_preemptions_total')


def entry_of(cell):
    return cell.get('policy') or f"{cell['n']}:{cell['budget']}"


def series(samples, step):
    out, first, last_t = [], None, None
    for s in samples:
        m = s.get('metrics') or {}
        if KV not in m:
            continue
        first = m.get(PREEMPT, 0.) if first is None else first
        if last_t is not None and s['at_s'] - last_t < step:
            continue
        last_t = s['at_s']
        out.append([round(s['at_s'], 1), round(m[KV], 4), int(m.get(RUNNING, 0)), int(m.get(WAITING, 0)), int(m.get(PREEMPT, 0.) - first)])
    return out


def cell_export(run, block, cell, correct, loose, step, tight=None):
    rows = [json.loads(line) for line in (run / block / f"{cell['cell']}.jsonl").read_text().splitlines()]
    samples = [json.loads(line) for line in (run / block / f"{cell['cell']}-server.jsonl").read_text().splitlines()]
    jobs = []
    for r in rows:
        if r['stream'] != 'target' or not r.get('measured'):
            continue
        latency = r.get('latency_s')
        on_time = r['status'] in ('completed', 'no_answer') and latency is not None and latency <= loose
        job = dict(t=round(r['at_s'], 2), latency=None if latency is None else round(latency, 2), on_time=on_time,
                   correct=int(correct.get((cell['rate_label'], cell['seed'], entry_of(cell), r['question_id']), (0, 0))[0]),
                   correct_on_time=int(correct.get((cell['rate_label'], cell['seed'], entry_of(cell), r['question_id']), (0, 0))[1]),
                   action=f"{r['n']}:{r['budget']}" if 'n' in r else entry_of(cell), status=r['status'])
        if r.get('policy'):
            signal = r.get('policy_signal') or {}
            job.update(reason=r.get('policy_reason'), kv=round(signal.get('kv', -1), 3))
            if 'kv_mean' in signal:
                job['kv_mean'] = round(signal['kv_mean'], 3)
        jobs.append(job)
    bins = {}
    for r in rows:
        if r['stream'] != 'background':
            continue
        b = bins.setdefault(int(r['at_s'] // 10) * 10, [0, 0, 0])
        b[0] += 1
        latency = r.get('latency_s') if r['status'] == 'completed' and r.get('latency_s') is not None else 1e9
        b[1] += int(latency > loose)
        b[2] += int(latency > (loose if tight is None else tight))
    return dict(series=series(samples, step), jobs=sorted(jobs, key=lambda j: j['t']),
                background=[[t, n, late, late_tight] for t, (n, late, late_tight) in sorted(bins.items())], wall_s=round(cell['cell_wall_s'], 1))


def run_export(name, run, entries, seed, step):
    run = Path(run)
    summary = json.loads((run / 'summary.json').read_text())
    manifest = json.loads((run / 'manifest.json').read_text())
    tight, loose = min(manifest['latency_targets_s']), max(manifest['latency_targets_s'])
    correct = {}
    for line in (run / 'scored.jsonl').read_text().splitlines():
        r = json.loads(line)
        correct[(r['rate'], r['seed'], r.get('policy') or f"{r['n']}:{r['budget']}", r['question'])] = (r['correct'], r['correct_loose'])
    out = dict(name=name, loose_target_s=round(loose, 2), tight_target_s=round(tight, 2),
               rates={}, rates_rps=manifest.get('rates_rps'))
    for rate in ('light', 'contended'):
        blocks = [b for b in manifest['completed'] if b.endswith(f'-{rate}')]
        if seed is not None:
            blocks = [b for b in blocks if b == f'seed-{seed}-{rate}']
        if not blocks:
            continue
        block = sorted(blocks)[0]
        cells = {entry_of(c): c for c in json.loads((run / block / 'cells.json').read_text()) if not c['control']}
        totals = {(a['policy'] or f"{a['n']}:{a['budget']}"): a for a in summary['actions'] if a['rate'] == rate}
        out['rates'][rate] = dict(block=block, entries={
            e: dict(cell_export(run, block, cells[e], correct, loose, step, tight),
                    correct_within_loose=round(totals[e]['correct_within_loose']['value'], 3),
                    per_gpu_s=round(totals[e]['correct_within_loose_per_gpu_s']['value'], 3), jobs_total=totals[e]['jobs'])
            for e in entries if e in cells and e in totals})
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--run', nargs=2, action='append', required=True, metavar=('NAME', 'RUN_DIR'))
    p.add_argument('--entries', nargs='+', default=list(ENTRIES))
    p.add_argument('--seed', type=int, default=None, help='seed to replay (default: the first completed block of each rate)')
    p.add_argument('--step', type=float, default=2.0, help='seconds between exported server samples')
    p.add_argument('--cross-gpu', help='cross-gpu.json from cross_gpu.py, shown as the comparison panel')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    data = dict(entries=args.entries, runs=[run_export(n, d, args.entries, args.seed, args.step) for n, d in args.run])
    if args.cross_gpu:
        data['cross_gpu'] = json.loads(Path(args.cross_gpu).read_text())['rows']
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('window.LATTE_REPLAY = ' + json.dumps(data, separators=(',', ':')) + ';\n')
    print(out, f'{out.stat().st_size / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
