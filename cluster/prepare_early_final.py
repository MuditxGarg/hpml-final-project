"""Freeze inputs for the changing-load early-final pilot on a separate live cohort."""
import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys
import time

from controller_study import read, sha, verify_bundle, write
from run_dynamic_load import MODEL, REVISION


def prepare(study):
    repo, bundle, out = (Path(study[key]) for key in ('repo', 'bundle', 'curated_output'))
    previous = Path(study['previous_bundle'])
    pipeline = repo / 'tcr_pipeline_full/tcr_pipeline'
    sys.path.insert(0, str(pipeline))
    from load_policy import load_policies
    from matched_real_answers import select_questions

    labels_dir = pipeline / 'tcr_results/main/rollouts_v2'
    chunks = sorted(labels_dir.glob('chunk_*.json'))
    labels = {r['id']: r for path in chunks for r in read(path)}
    prompts = read(previous / 'prompts.json')
    old_cohort = read(previous / 'cohort/plan.json')
    excluded = {q['id'] for q in old_cohort['questions']} | set(old_cohort['excluded_ids'])
    if len(excluded) != 125 or len(prompts) != 500 or {p['id'] for p in prompts} != labels.keys():
        raise ValueError('Expected 500 unique prompts and 125 excluded questions from the two prior cohorts')
    pool = [dict(p, level=labels[p['id']]['level']) for p in prompts if p['id'] not in excluded]
    questions = select_questions(pool, 50, 20261207, proportional=True)
    ids = {q['id'] for q in questions}
    if ids & excluded or len(ids) != 50:
        raise ValueError('Invalid early-final cohort')
    bundle.mkdir(parents=True, exist_ok=False)
    for directory in ('cohort', 'source', 'cluster'):
        (bundle / directory).mkdir()
    write(bundle / 'cohort/plan.json', dict(
        name='Early final answers under changing load', model=MODEL, revision=REVISION,
        seed=20261207, questions=questions, excluded_ids=sorted(excluded),
        level_counts=dict(Counter(q['level'] for q in questions)),
        selection='50 of 375 eligible IDs, sampled proportionally by MATH level with fixed cohort seed',
        prompts_sha256=sha(previous / 'prompts.json'), prior_plan_sha256=sha(previous / 'cohort/plan.json'),
        label_sha256={p.name: sha(p) for p in chunks}, vote_rule=old_cohort['vote_rule']))
    write(bundle / 'cohort/gold.json', {q['id']: labels[q['id']]['gold'] for q in questions})
    shutil.copy2(previous / 'prompts.json', bundle / 'prompts.json')
    shutil.copy2(previous / 'lengths.json', bundle / 'lengths.json')
    write(bundle / 'background-prompts.json', [p for p in prompts if p['id'] not in ids])
    candidate = '1:0+final@1024'
    write(bundle / 'policies.json', [
        dict(kind='mixture', name='fixed-early-final', shares={candidate: 1.}),
        dict(kind='threshold', name='load-aware-early-final', fallback=candidate, max_signal_age_s=5,
             rules=[dict(action='1:0', kv_below=.5, waiting_at_most=0)]),
        dict(kind='mixture', name='mix-early-final', shares={'1:0': .56, candidate: .44})])
    load_policies(bundle / 'policies.json')
    write(bundle / 'protocol.json', dict(
        model=MODEL, revision=REVISION, questions=50, cohort_seed=20261207, serving_seeds=[20261208, 20261209],
        actions=['1:0'], measurement_phases=8, warmup_s=60, target_fraction=.05, bootstrap_draws=2000,
        calibration_ladder=dict(rates_rps=[1., 1.5, 2., 3., 3.5, 4., 4.5, 5.], diagnose_anchor=False),
        primary='fixed-early-final minus 1:0, correct within loose target per generated-token-attributed GPU-second',
        timely_quality_margin=-.05, background_constraint='failure-aware nearest-rank p95 per seed/arrival phase',
        design_sha256=sha(out / 'design.md')))
    for file in pipeline.glob('*.py'):
        shutil.copy2(file, bundle / 'source' / file.name)
    for name in ('controller_study.py', 'run_dynamic_load.py', 'run_controller_study.sbatch', 'prepare_early_final.py',
                 'controller_report.py', 'report_early_final.py'):
        shutil.copy2(repo / 'cluster' / name, bundle / 'cluster' / name)
    shutil.copy2(out / 'design.md', bundle / 'design.md')
    write(bundle / 'provenance.json', dict(frozen_unix_s=time.time(), previous_bundle=str(previous),
                                           inputs_sha256=sha(Path(study['root']) / 'study.json')))
    write(bundle / 'SHA256.json', {str(p.relative_to(bundle)): sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()})
    verify_bundle(bundle)
    for path in bundle.rglob('*'):
        if path.is_file():
            path.chmod(0o444)
    for name in ('protocol.json', 'policies.json', 'provenance.json', 'SHA256.json'):
        shutil.copyfile(bundle / name, out / name)
    shutil.copyfile(bundle / 'cohort/plan.json', out / 'cohort.json')
    print('Frozen', len(ids), 'questions in', bundle, 'manifest SHA256', sha(bundle / 'SHA256.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    prepare(read(parser.parse_args().study))
