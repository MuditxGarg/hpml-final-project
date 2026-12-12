"""Audit and report complete seed blocks from the early-final pilot."""
import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from controller_report import entry, estimate, gap, phase_background, rows, save_csv
from controller_study import read, sha, verify_bundle, write


def report(study):
    root, bundle, out = (Path(study[key]) for key in ('root', 'bundle', 'curated_output'))
    verify_bundle(bundle)
    sys.path.insert(0, str(bundle / 'source'))
    from load_policy import load_policies
    from matched_real_answers import recorded_action

    attempt = root / 'attempt-1'
    blocks = [p.parent / name for p in sorted((attempt / 'runs').glob('*/manifest.json')) for name in read(p)['completed']]
    submission = read(root / 'submission.json')
    job = submission['job_id']
    accounting = subprocess.check_output(['sacct', '-j', str(job), '-P',
        '--format=JobID,State,ExitCode,Start,End,ElapsedRaw,TimelimitRaw,AllocTRES%80,NodeList'], text=True)
    (out / 'slurm-accounting.txt').write_text(accounting)
    for src, name in [('hardware.json', 'hardware.json'), ('execution.json', 'execution.json'),
                      ('calibration/calibration.json', 'calibration.json')]:
        if (attempt / src).is_file():
            shutil.copyfile(attempt / src, out / name)
    write(out / 'sources.json', dict(raw_root=str(root), bundle_manifest_sha256=sha(bundle / 'SHA256.json'),
                                      gpu_job=job, complete_blocks=[str(b) for b in blocks]))
    if not blocks:
        write(out / 'result.json', dict(status='no_complete_blocks', gpu_job=job))
        (out / 'README.md').write_text('# Early final answers under changing load\n\n'
            'No complete five-condition block was available. [Study design](design.md) · [Allocation](slurm-accounting.txt)\n')
        return
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', TOKENIZERS_PARALLELISM='false', PYTHONDONTWRITEBYTECODE='1')
    command = [str(Path(study['assets']) / 'gpu-env/bin/python'), '-B', str(bundle / 'source/15_matched_real_answers.py')]
    pooled = root / 'pooled'
    if not pooled.exists():
        with TemporaryDirectory(dir=root) as temp:
            dest = Path(temp) / 'pooled'
            subprocess.run([*command, 'assemble', '--blocks', *map(str, blocks), '--out', str(dest)], check=True, env=env)
            subprocess.run([*command, 'score', '--out', str(dest), '--gold', str(bundle / 'cohort/gold.json'),
                            '--draws', '2000'], check=True, env=env)
            dest.rename(pooled)
    manifest, summary = read(pooled / 'manifest.json'), read(pooled / 'summary.json')
    if set(manifest['completed']) != {b.name for b in blocks}:
        raise ValueError('Pooled block list disagrees with complete manifests')
    for name in ('summary.json', 'scored.jsonl'):
        shutil.copyfile(pooled / name, out / name)
    records = rows(pooled / 'scored.jsonl')
    lookup = {(r['seed'], entry(r), r['question']): r for r in records}
    plan = read(bundle / 'cohort/plan.json')
    cohort = {q['id'] for q in plan['questions']}
    if len(cohort) != 50 or cohort.intersection(plan['excluded_ids']):
        raise ValueError('Pilot cohort disagrees with the design')
    _, policies = load_policies(bundle / 'policies.json')
    policies = {p.name: p for p in policies}
    conditions = {'0:0', '1:0', *policies}
    if len(lookup) != len(records) or len(records) != 50 * (len(conditions) - 1) * len(blocks):
        raise ValueError('Missing or duplicate scored targets')
    loose = summary['latency_targets_s']['loose']
    phases, stages = [], []
    for block in blocks:
        cells = read(block / 'cells.json')
        if len(cells) != len(conditions) or {entry(c) for c in cells} != conditions:
            raise ValueError(f'Incomplete condition set in {block}')
        reference = None
        for cell in cells:
            name = entry(cell)
            raw = rows(block / (cell['cell'] + '.jsonl'))
            sig = sorted((r['id'], r['stream'], r['at_s'], r.get('prompt_index'), r.get('question_id'),
                          r.get('phase')) for r in raw)
            if reference is None:
                reference = sig
            if sig != reference:
                raise ValueError(f'Arrival trace mismatch in {block}/{name}')
            for phase in manifest['schedules']['square']:
                if phase['phase'] == 'warmup':
                    continue
                bg = [r for r in raw if r['stream'] == 'background' and r['measured'] and r['phase'] == phase['phase']]
                phases.append(dict(seed=cell['seed'], condition=name, phase=phase['phase'], **phase_background(bg, loose)))
            targets = [r for r in raw if r['stream'] == 'target' and r['measured']]
            if len(targets) != 50 or {r['question_id'] for r in targets} != cohort:
                raise ValueError('Missing target arrivals')
            if cell['control']:
                if any(r['status'] != 'not_offered_control' for r in targets):
                    raise ValueError('Unexpected target traffic in background control')
                continue
            for raw_job in targets:
                q = raw_job['question_id']
                record = lookup[cell['seed'], name, q]
                chosen = recorded_action(raw_job)
                if chosen is None and raw_job['status'] not in ('timeout', 'error', 'censored', 'drop'):
                    raise ValueError('Delivered target has no recorded action')
                if name in policies and chosen is not None:
                    action, reason = policies[name].choose(raw_job.get('policy_signal'), cell['seed'], q)
                    actual = (raw_job['n'], raw_job['budget'])
                    if 'shallow_final_after' in raw_job:
                        actual += (raw_job['shallow_final_after'],)
                    if action != actual or reason != raw_job['policy_reason']:
                        raise ValueError('Recorded choice disagrees with frozen policy')
                parts = raw_job.get('parts', [])
                sent = any(p.get('final_requested', False) for p in parts)
                if record['chosen'] != chosen or record['tokens'] != sum(p['completion_tokens'] for p in parts):
                    raise ValueError('Scored action or token accounting disagrees with raw trace')
                if sent and (chosen != '1:0+final@1024' or not parts[0]['shallow_cap_hit']):
                    raise ValueError('Unexpected final-stage trigger')
                if record['correct_loose'] != int(record['correct'] and record['latency_s'] is not None and record['latency_s'] <= loose):
                    raise ValueError('Inconsistent deadline grade')
                stages.append(dict(seed=cell['seed'], condition=name, question=q, selected=chosen, phase=record['phase'],
                                   second_stage=sent, status=record['status'], correct=record['correct'],
                                   correct_loose=record['correct_loose'], tokens=record['tokens'], gpu_s=record['gpu_s']))
    save_csv(out / 'background-by-phase.csv', phases)
    save_csv(out / 'target-stages.csv', stages)
    metric = 'correct_within_loose_per_gpu_s'
    fixed, adaptive, mix = 'fixed-early-final', 'load-aware-early-final', 'mix-early-final'
    primary = gap(summary, fixed, '1:0', metric)
    quality = gap(summary, fixed, '1:0', 'correct_within_loose')
    results = {}
    for name in ('1:0', fixed, adaptive, mix):
        group = [r for r in stages if r['condition'] == name]
        cells = [c for c in summary['cells'] if entry(c) == name]
        stage2 = [r for r in group if r['second_stage']]
        costs = sum(r['gpu_s'] for r in group)
        timely = sum(r['correct_loose'] for r in group)
        results[name] = dict(jobs=len(group), timely=timely, correct=sum(r['correct'] for r in group),
            statuses=dict(Counter(r['status'] for r in group)), assigned_early=sum(r['selected'] == '1:0+final@1024' for r in group),
            second_stages=len(stage2), second_stage_correct=sum(r['correct'] for r in stage2),
            second_stage_timely=sum(r['correct_loose'] for r in stage2), tokens=sum(r['tokens'] for r in group),
            attributed_gpu_s=costs, attributed_efficiency=timely / costs if costs else None,
            whole_cell_goodput=sum(c['target_correct_loose'] + c['background_within_loose'] for c in cells) / sum(c['cell_wall_s'] for c in cells),
            measurement_preemptions=sum(c['preemptions'] for c in cells),
            background_phase_violations=sum(not p['meets_loose'] for p in phases if p['condition'] == name))
    if len(phases) != 8 * len(conditions) * len(blocks):
        raise ValueError('Incomplete background phases')
    margin = read(bundle / 'protocol.json')['timely_quality_margin']
    supported = primary['ci95'][0] > 0 and quality['ci95'][0] >= margin and not (
        results[fixed]['background_phase_violations'] or summary['warnings'])
    result = dict(status='complete' if len(blocks) == 2 else 'one_complete_block', gpu_job=job,
        seeds=sorted({r['seed'] for r in records}), questions=len(cohort), cells=len(summary['cells']),
        target_decisions=len(records), loose_target_s=loose, primary=primary, timely_quality_difference=quality,
        primary_passes_all_guards=supported, guards=dict(min_efficiency_lower_bound=0, timely_quality_margin=margin),
        background_phases=len(phases), background_violations=sum(not p['meets_loose'] for p in phases),
        power_warnings=summary['warnings'], conditions=results,
        adaptive_minus={other: dict(efficiency=gap(summary, adaptive, other, metric),
                                    timely_quality=gap(summary, adaptive, other, 'correct_within_loose')) for other in ('1:0', fixed, mix)})
    write(out / 'result.json', result)
    lines = ['# Early final answers under changing load', '',
        f'{len(blocks)} of two serving seeds completed on 50 questions. The {len(summary["cells"])} matched cells '
        f'produced {len(records)} target decisions. The loose latency target was {loose:.3f} seconds.', '',
        f'Fixed early final minus standard cheap measured **{estimate(primary)} correct on-time answers per attributed GPU-second**. '
        f'The paired timely-correct fraction difference was {estimate(quality)}. '
        f'The candidate {"met" if supported else "fell short of"} the joint efficiency, timely-quality and background criteria.', '',
        '| Condition | Timely / jobs | Eventual correct | Generated tokens | Correct on time / attributed GPU-s | Whole-cell goodput / s | Early final assigned | Second stages | Correct on time after stage 2 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name, c in results.items():
        lines.append(f'| {name} | {c["timely"]}/{c["jobs"]} | {c["correct"]} | {c["tokens"]:,} | '
                     f'{c["attributed_efficiency"]:.3f} | {c["whole_cell_goodput"]:.3f} | {c["assigned_early"]} | '
                     f'{c["second_stages"]} | {c["second_stage_timely"]} |')
    lines += ['', '## Does reacting to load help?', '']
    for name, contrast in result['adaptive_minus'].items():
        lines.append(f'- Load-aware early final minus {name} measured {estimate(contrast["efficiency"])} on efficiency '
                     f'and {estimate(contrast["timely_quality"])} on the timely-correct fraction.')
    lines += ['', f'Across all conditions, {result["background_violations"]} of {len(phases)} background arrival phases exceeded the loose target '
             f'or had an unavailable p95. The power check recorded {len(summary["warnings"])} warnings.', '',
             'Intervals use 2,000 paired resamples of questions with serving repeats kept together. Secondary intervals are pointwise. '
             'Token attribution charges both generations and approximates GPU time by generated-token share. Whole-cell goodput also counts timely synthetic background requests. '
             'The stage-2 counts describe delivered answers and do not identify which individual responses the intervention rescued.', '',
             '[Frozen design](design.md) · [Pilot results](result.json) · [All paired intervals](summary.json) · '
             '[Target stages](target-stages.csv) · [Background phases](background-by-phase.csv) · '
             '[Calibration](calibration.json) · [Allocation](slurm-accounting.txt) · [Source hashes](sources.json)']
    (out / 'README.md').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    report(read(parser.parse_args().study))
