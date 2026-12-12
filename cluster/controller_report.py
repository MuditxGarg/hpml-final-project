"""Collect complete blocks and write the prespecified controller-study report on CPU."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from controller_study import read, sha, write


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line]


def entry(value):
    return value.get('policy') or f'{value["n"]}:{value["budget"]}'


def gap(summary, first, second, metric):
    for row in summary['paired_differences']:
        name = lambda v: v if isinstance(v, str) else f'{v[0]}:{v[1]}'
        a, b = name(row['action']), name(row['minus'])
        if row['metric'] == metric and {a, b} == {first, second}:
            sign = 1 if a == first else -1
            interval = sorted(sign * x for x in row['ci95']) if row['ci95'] else None
            return dict(value=sign * row['value'], ci95=interval, questions=row['questions'])
    return None


def save_csv(path, records):
    if not records:
        return
    with Path(path).open('w') as file:
        writer = csv.DictWriter(file, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def p95(values):
    if not values:
        return None
    values = sorted(values)
    location = .95 * (len(values) - 1)
    lower = int(location)
    return values[lower] + (values[min(lower + 1, len(values) - 1)] - values[lower]) * (location - lower)


def phase_background(records, limit):
    """Report completed-request p95 and a failure-aware nearest-rank p95.

    Failures occupy the infinite tail. Keep infinity out of JSON/CSV by using
    None plus an explicit incomplete-tail flag. Missing phases cannot pass.
    """
    completed = sorted(r['latency_s'] for r in records if r['status'] == 'completed')
    rank = math.ceil(.95 * len(records)) - 1
    incomplete_tail = bool(records) and rank >= len(completed)
    unconditional = completed[rank] if records and not incomplete_tail else None
    return dict(jobs=len(records), completed=len(completed), failures=len(records) - len(completed),
                completed_p95_s=p95(completed), unconditional_p95_s=unconditional,
                incomplete_p95_tail=incomplete_tail,
                within_loose=sum(x <= limit for x in completed),
                meets_loose=bool(records) and unconditional is not None and unconditional <= limit)


def fmt(value, digits=3):
    return '—' if value is None else f'{value:.{digits}f}'


def estimate(value):
    if not value:
        return 'unavailable'
    return f'{value["value"]:+.3f} (95% CI {value["ci95"][0]:+.3f} to {value["ci95"][1]:+.3f})'


def plot_cell(block, cell, schedule, limit, destination):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    records = rows(block / (cell['cell'] + '.jsonl'))
    samples = rows(block / (cell['cell'] + '-server.jsonl'))
    valid = [r for r in samples if r.get('metrics')]
    if not valid:
        return None
    times = [r['at_s'] for r in valid]
    metric = lambda key: [r['metrics'].get(key, 0) for r in valid]
    fig, axes = plt.subplots(5, 1, figsize=(10, 9), sharex=True, layout='constrained')
    for ax in axes:
        for phase in schedule:
            if phase['phase'] == 'warmup':
                color = '#eeeeee'
            else:
                color = '#e7edf8' if phase['rate_label'] == 'contended' else '#f5faf5'
            ax.axvspan(phase['start_s'], phase['end_s'], color=color, zorder=0)
        ax.grid(alpha=.2)
    axes[0].plot(times, metric('vllm:kv_cache_usage_perc'), color='#355c92')
    axes[0].axhline(.5, color='black', ls=':', lw=1)
    axes[0].axhline(.8, color='black', ls=':', lw=1)
    axes[0].set_ylabel('KV fraction')
    axes[1].plot(times, metric('vllm:num_requests_waiting'), color='#a35d31')
    axes[1].set_ylabel('Waiting requests')
    preemptions = metric('vllm:num_preemptions_total')
    axes[2].plot(times, [v - preemptions[0] for v in preemptions], color='#8c425f')
    axes[2].set_ylabel('Preemptions\n(cumulative)')
    targets = [r for r in records if r['stream'] == 'target' and r['measured']]
    action = {'1:0': 0, '1:2048': 1, '4:0': 2}
    offered = [r for r in targets if 'n' in r]
    axes[3].scatter([r['at_s'] for r in offered], [action.get(f'{r["n"]}:{r["budget"]}', -1) for r in offered], s=12)
    axes[3].set_yticks([0, 1, 2], ['cheap', 'depth', 'width'])
    axes[3].set_ylabel('Target choice')
    for stream, color in [('background', '#888888'), ('target', '#205fac')]:
        group = [r for r in records if r['stream'] == stream and r['measured'] and r.get('latency_s') is not None]
        axes[4].scatter([r['at_s'] for r in group], [r['latency_s'] for r in group], s=5, alpha=.5, color=color, label=stream)
    axes[4].axhline(limit, color='#b42d31', ls='--', label='loose target')
    axes[4].set_ylabel('Latency (s)')
    axes[4].set_xlabel('Scheduled arrival / telemetry time from cell start (s)')
    axes[4].legend(loc='upper left', ncol=3, fontsize=8)
    fig.suptitle(f'Seed {cell["seed"]}: {entry(cell)} | blue shading: contended, green: light')
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destination, dpi=160)
    plt.close(fig)
    return str(destination.name)


def collect(study):
    root, bundle, curated = (Path(study[k]) for k in ('root', 'bundle', 'curated_output'))
    curated.mkdir(parents=True, exist_ok=True)
    watchdog = read(root / 'watchdog.json')
    source = bundle / 'source'
    gpu_python = Path(study['assets']) / 'gpu-env/bin/python'
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='2',
               PYTHONDONTWRITEBYTECODE='1', TOKENIZERS_PARALLELISM='false')
    blocks = []
    attempts = []
    for attempt in watchdog['attempts']:
        out = Path(attempt['output'])
        if (out / 'execution.json').exists():
            attempts.append(read(out / 'execution.json'))
        for manifest_path in sorted((out / 'runs').glob('*/manifest.json')):
            manifest = read(manifest_path)
            for name in manifest['completed']:
                blocks.append(manifest_path.parent / name)
    write(curated / 'job-accounting.json', watchdog)
    write(curated / 'attempts.json', attempts)
    for name in ('protocol.json', 'policies.json', 'SHA256.json'):
        shutil.copyfile(bundle / name, curated / name)
    if (bundle / 'design.md').is_file():
        shutil.copyfile(bundle / 'design.md', curated / 'design.md')
    shutil.copyfile(bundle / 'cohort/plan.json', curated / 'cohort.json')
    write(curated / 'sources.json', dict(root=str(root), bundle=str(bundle), collected_unix_s=time.time(),
                                      complete_blocks=[str(b) for b in blocks], bundle_sha256=sha(bundle / 'SHA256.json')))
    if not blocks:
        (curated / 'README.md').write_text('# Controller width ablation — no complete comparison\n\n'
            'No complete eight-condition seed block was available. No policy comparison can be inferred.\n\n'
            f'Raw study evidence: `{root}`. See [attempts](attempts.json) and [allocation accounting](job-accounting.json).\n')
        write(root / 'collection.json', dict(status='no_complete_blocks', curated=str(curated)))
        return

    def invoke(arguments):
        subprocess.run([str(gpu_python), str(source / '15_matched_real_answers.py'), *map(str, arguments)],
                       env=env, cwd=study['repo'], check=True)

    # Salvage complete blocks even if a later cell or the GPU runner failed.
    for run in sorted({b.parent for b in blocks}):
        if not (run / 'summary.json').exists():
            invoke(['score', '--out', run, '--gold', bundle / 'cohort/gold.json'])
    pooled = root / 'pooled'
    if not pooled.exists():
        invoke(['assemble', '--blocks', *blocks, '--out', pooled])
        manifest = read(pooled / 'manifest.json')
        manifest['policies'] = read(bundle / 'policies.json')
        manifest['configuration']['seeds'] = sorted({read(b / 'cells.json')[0]['seed'] for b in blocks})
        manifest['configuration']['policies'] = str(bundle / 'policies.json')
        # Each block retains its own control and segment; source manifests retain server provenance.
        manifest['source_manifests'] = [str(b.parent / 'manifest.json') for b in blocks]
        write(pooled / 'manifest.json', manifest)
    if not (pooled / 'summary.json').exists():
        invoke(['score', '--out', pooled, '--gold', bundle / 'cohort/gold.json'])
    summary = read(pooled / 'summary.json')
    manifest = read(pooled / 'manifest.json')
    loose = summary['latency_targets_s']['loose']
    for name in ('summary.json', 'scored.jsonl', 'manifest.json'):
        shutil.copyfile(pooled / name, curated / name)
    calibration = Path(manifest['calibration_source'])
    shutil.copyfile(calibration, curated / 'calibration.json')
    write(curated / 'hardware.json', manifest['hardware_user_supplied'])
    scored = rows(pooled / 'scored.jsonl')
    phase_rows, target_rows, signals = [], [], []
    figures = []
    for block in blocks:
        for cell in read(block / 'cells.json'):
            raw = rows(block / (cell['cell'] + '.jsonl'))
            for phase in manifest['schedules']['square']:
                if phase['phase'] == 'warmup':
                    continue
                background = [r for r in raw if r['stream'] == 'background' and r['measured'] and r.get('phase') == phase['phase']]
                phase_rows.append(dict(seed=cell['seed'], condition=entry(cell), phase=phase['phase'],
                                       phase_rate=phase['rate_label'], **phase_background(background, loose)))
                target = [r for r in scored if r['seed'] == cell['seed'] and entry(r) == entry(cell) and r.get('phase') == phase['phase']]
                if target:
                    target_rows.append(dict(seed=cell['seed'], condition=entry(cell), phase=phase['phase'], jobs=len(target),
                                            correct=sum(r['correct'] for r in target), correct_loose=sum(r['correct_loose'] for r in target),
                                            attributed_gpu_s=sum(r['gpu_s'] for r in target)))
            for r in raw:
                if r['stream'] == 'target' and r['measured'] and r.get('policy'):
                    signal = r.get('policy_signal') or {}
                    signals.append(dict(seed=cell['seed'], condition=entry(cell), question=r['question_id'],
                                        at_s=r['at_s'], phase=r.get('phase'), chosen=f'{r["n"]}:{r["budget"]}',
                                        reason=r.get('policy_reason'), kv=signal.get('kv'), waiting=signal.get('waiting'),
                                        running=signal.get('running'), age_s=signal.get('age_s')))
            if cell['n'] != 0:
                name = f'seed-{cell["seed"]}-{entry(cell).replace(":", "-")}.png'
                result = plot_cell(block, cell, manifest['schedules']['square'], loose, curated / 'figures' / name)
                if result:
                    figures.append(result)
    save_csv(curated / 'background-by-phase.csv', phase_rows)
    save_csv(curated / 'targets-by-phase.csv', target_rows)
    save_csv(curated / 'policy-decisions.csv', signals)
    save_csv(curated / 'cells.csv', [{k: v for k, v in c.items() if not isinstance(v, (dict, list))} for c in summary['cells']])
    primary = gap(summary, 'two-action-kv', '1:0', 'correct_within_loose_per_gpu_s')
    controller_phases = [r for r in phase_rows if r['condition'] == 'two-action-kv']
    violations = [r for r in controller_phases if not r['meets_loose']]
    supported = bool(primary and primary['ci95'][0] > 0 and not violations and not summary['warnings'])
    write(curated / 'primary.json', dict(comparison=primary, background_phase_violations=violations,
                                        power_warnings=summary['warnings'], supports_efficiency_claim=supported))
    lines = ['# Controller width ablation on RTX A6000', '',
             f'{len(blocks)} of 3 planned seed blocks completed; {len(summary["cells"])} cells, '
             f'{len(scored)} target decisions, 75 distinct questions. Seeds repeat questions and are not independent question samples.', '',
             f'Primary difference, two-action controller minus cheap: **{estimate(primary)} correct on-time answers per attributed GPU-second**. '
             + ('This supports the prespecified efficiency claim in this configuration.' if supported else
                'The prespecified efficiency claim is not established by this study.'), '',
             f'The new controller violated the loose background target in {len(violations)} of {len(controller_phases)} seed/phase checks. '
             f'Frozen latency targets: tight {summary["latency_targets_s"]["tight"]:.3f}s, loose {loose:.3f}s. '
             f'Fresh light/contended rates: {manifest["rates_rps"]["light"]:.4f}/{manifest["rates_rps"]["contended"]:.4f} requests/s.', '',
             'GPU seconds are estimated from generated-token share of whole-cell wall time. Background is synthetic; target answers are real and graded. '
             'Intervals resample paired questions with all seed replicates together. Secondary intervals are pointwise. '
             + ('One serving seed was observed, so seed-to-seed variation is unmeasured.' if len(blocks) == 1 else
                'The small number of serving seeds provides limited evidence about future seed variability.'), '',
             '## Pooled conditions', '',
             '| Condition | Accuracy | Correct within loose | Correct within loose / attributed GPU-s | Whole-cell goodput / s | Preemptions in measurement window |',
             '|---|---:|---:|---:|---:|---:|']
    measured_conditions = {entry(c) for c in summary['cells']}
    measured_actions = [a for a in summary['actions'] if entry(a) in measured_conditions]
    for action in measured_actions:
        cells = [c for c in summary['cells'] if entry(c) == entry(action)]
        goodput = sum(c['target_correct_loose'] + c['background_within_loose'] for c in cells) / sum(c['cell_wall_s'] for c in cells)
        lines.append(f'| {entry(action)} | {fmt(action["accuracy"]["value"])} | {fmt(action["correct_within_loose"]["value"])} | '
                     f'{fmt(action["correct_within_loose_per_gpu_s"]["value"])} | {goodput:.3f} | {sum(c["preemptions"] or 0 for c in cells):.0f} |')
    if len(measured_actions) < len(summary['actions']):
        lines += ['', 'The scoring summary also includes a hindsight reference calculated from the measured fixed actions.']
    lines += ['', '## Secondary paired differences', '',
              '| New controller minus | Correct within loose | Correct within loose / attributed GPU-s |', '|---|---:|---:|']
    for other in ('1:0', '1:2048', '4:0', 'kv-ladder', 'mix-kv-ladder', 'mix-two-action-kv'):
        lines.append(f'| {other} | {estimate(gap(summary, "two-action-kv", other, "correct_within_loose"))} | '
                     f'{estimate(gap(summary, "two-action-kv", other, "correct_within_loose_per_gpu_s"))} |')
    lines += ['', '## Per-seed results', '',
              '| Seed | Condition | Correct / jobs (loose) | Attributed efficiency | Background p95 (s) | Violating phases / 8 | Preemptions in measurement window |',
              '|---|---|---:|---:|---:|---:|---:|']
    for c in summary['cells']:
        violated = sum(not r['meets_loose'] for r in phase_rows if r['seed'] == c['seed'] and r['condition'] == entry(c))
        efficiency = c['target_correct_loose'] / c['target_gpu_s'] if c['target_gpu_s'] else None
        lines.append(f'| {c["seed"]} | {entry(c)} | {c["target_correct_loose"]}/{c["target_jobs"]} | {fmt(efficiency)} | '
                     f'{fmt(c["background_p95_s"])} | {violated} | {fmt(c["preemptions"], 0)} |')
    lines += ['', '## Actual policy shares and failures', '']
    for a in measured_actions:
        if a['policy']:
            lines.append(f'- {a["policy"]}: {a.get("chosen")}; reasons: {a.get("reasons")}.')
        lines.append(f'- {entry(a)} status counts: {a["statuses"]}.')
    lines += ['', '## Machine-state checks', '']
    lines += ['- ' + w for w in summary['warnings']] or ['No power-state warnings in complete blocks.']
    lines += ['', '## Evidence and reproduction', '',
              '[Frozen protocol](protocol.json), [policies](policies.json), [cohort](cohort.json), '
              '[source/input hashes](SHA256.json), [calibration](calibration.json), [hardware](hardware.json), '
              '[summary and all intervals](summary.json), [scored target records](scored.jsonl), [cell metrics](cells.csv), '
              '[background by each arrival phase](background-by-phase.csv), [target phase counts](targets-by-phase.csv), '
              '[policy choices and signals](policy-decisions.csv), [allocation accounting](job-accounting.json).', '',
              'Background constraints use failure-aware nearest-rank p95 for every seed and each of the eight measurement arrival phases; '
              'the CSV also preserves interpolated p95 among completed requests. A failed request occupies the infinite tail. '
              'Arrival phases can differ from completion phases. Phase GPU attribution is approximate because it uses whole-cell token shares.', '',
              f'Raw complete and partial traces, logs, checkpoints and immutable input bundle: `{root}`. '
              'Only complete eight-condition blocks enter these comparisons. No evaluation outcome changed policies or mixtures.', '',
              'The cohort excludes the prior 50-question A6000 pilot. Earlier MATH-500 work means it is not an untouched benchmark. '
              'Removing width alone is the intervention; threshold, stale-signal fallback and other serving settings remain frozen.', '',
              '## Transition diagnostics', '',
              'Tables report server counters, waiting requests and KV usage during the measurement window. '
              'Plots retain the full trace, including warm-up (gray) and drain (unshaded), so plotted cumulative preemptions '
              'can exceed the measurement-window totals. Request latencies follow measured arrivals through completion. '
              'Dotted KV lines mark the original 0.5 and 0.8 thresholds; the new controller uses only 0.5.', '']
    for figure in figures:
        lines.append(f'- [{figure.removesuffix(".png")}](figures/{figure})')
    (curated / 'README.md').write_text('\n'.join(lines) + '\n')
    write(root / 'collection.json', dict(status='complete', complete_seed_blocks=len(blocks), curated=str(curated),
                                       primary=primary, background_violations=len(violations), finished_unix_s=time.time()))
    print(curated / 'README.md', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', type=Path, required=True)
    args = parser.parse_args()
    collect(read(args.study))


if __name__ == '__main__':
    main()
