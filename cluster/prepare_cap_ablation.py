"""Freeze three direct-answer strategies, fresh questions and counterbalanced recorded workloads."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from pathlib import Path
import random
import shutil
import sys

from controller_study import read, sha, verify_bundle, write
from run_dynamic_load import MODEL, REVISION


SOURCE_SHA = '2f1e5b666d4e3055fdbba98598ce2ec307767b9064e03e2fa46676dbcc7d0bf8'
SOURCE_URL = 'https://raw.githubusercontent.com/Azure/AzurePublicDataset/790921015d50dd6aae7f7e47f39ba0e235ad6b08/data/AzureLLMInferenceTrace_conv.csv'
COUNT = 54
COHORT_SEED = 20261212
SEEDS = list(range(20261220, 20261226))
STANDARD, CAP, FINAL, CONTROL = [1, 0], 'cap-only', 'cap-plus-final', [0, 0]


def prior_questions(repo, out, known):
    excluded, sources = set(), {}
    for path in sorted((repo/'docs/results').rglob('scored.jsonl')):
        if out in path.parents:
            continue
        import json
        ids = {r.get('question') for r in map(json.loads, path.read_text().splitlines())} & known
        excluded.update(ids)
        sources[str(path.relative_to(repo))] = dict(sha256=sha(path), questions=len(ids))
    for path in sorted((repo/'docs/results').glob('2026-11*/**/plan.json')):
        plan = read(path)
        ids = {v.get('id') for key in ('questions', 'blocks') for v in plan.get(key, []) if isinstance(v, dict)} & known
        if ids:
            excluded.update(ids)
            sources[str(path.relative_to(repo))] = dict(sha256=sha(path), questions=len(ids))
    return excluded, sources


def timestamp_ticks(value):
    """100-nanosecond ticks from the CSV clock, used only through differences."""
    seconds, fraction = value.split('.')
    if len(fraction) != 7 or not fraction.isdigit():
        raise ValueError(f'Unexpected timestamp precision {value!r}')
    epoch = datetime(1970, 1, 1)
    return int((datetime.fromisoformat(seconds) - epoch).total_seconds()) * 10_000_000 + int(fraction)


def make_arrivals(source, panels):
    if sha(source) != SOURCE_SHA:
        raise ValueError('Azure trace checksum differs from the pinned original')
    with source.open(newline='') as f:
        clock = [row['TIMESTAMP'] for row in csv.DictReader(f)]
    times = [timestamp_ticks(v) for v in clock]
    if times != sorted(times) or len(times) < 6 * (16 * COUNT + 1):
        raise ValueError('Insufficient chronological data for six independent excerpts')
    blocks = {}
    for i, seed in enumerate(SEEDS):
        panel = i % 3
        ids = list(panels[panel])
        rng = random.Random(f'{seed}:recorded-targets')
        rng.shuffle(ids)
        n = COUNT * 16
        first = (2 * i + 1) * len(times) // 12 - n // 2
        span = times[first+n] - times[first]
        targets = {16*j + rng.randrange(16): q for j, q in enumerate(ids)}
        slots = [[(times[first+j] - times[first]) / span, targets.get(j)] for j in range(n)]
        arms = [STANDARD, CAP, FINAL]
        order = arms[panel:] + arms[:panel] + [CONTROL]
        if i % 2:
            order.reverse()
        blocks[str(seed)] = dict(panel=panel+1, order=order, arrivals=slots, first_data_row_zero_based=first,
                                 first_timestamp=clock[first], end_timestamp_exclusive=clock[first+n],
                                 source_span_s=span/10_000_000, measurement_arrivals=n)
    return dict(source=dict(name='Azure public LLM inference conversation trace, 2023 release',
                            url=SOURCE_URL, sha256=SOURCE_SHA, rows=len(times), license='CC BY 4.0',
                            attribution='Patel et al., Splitwise, ISCA 2024. Selected excerpts and rescaled invocation times.'),
                targets_per_block=COUNT, measurement_intervals=4, blocks=blocks)


def prepare(study):
    repo, root, out, bundle = (Path(study[k]) for k in ('repo', 'root', 'curated_output', 'bundle'))
    pipeline = repo/'tcr_pipeline_full/tcr_pipeline'
    sys.path.insert(0, str(pipeline))
    from matched_real_answers import select_questions
    from load_policy import load_policies
    prior = Path(study['previous_bundle'])
    prompts = read(prior/'prompts.json')
    chunks = sorted((pipeline/'tcr_results/main/rollouts_v2').glob('chunk_*.json'))
    labels = {r['id']: r for p in chunks for r in read(p)}
    if {p['id'] for p in prompts} != labels.keys() or len(labels) != 500:
        raise ValueError('Prompt and gold corpora must match all 500 IDs')
    excluded, sources = prior_questions(repo, out, set(labels))
    pool = [dict(p, level=labels[p['id']]['level']) for p in prompts if p['id'] not in excluded]
    if len(pool) != 169:
        raise ValueError(f'Expected 169 live-eligible questions, observed {len(pool)}')
    questions = select_questions(pool, 3 * COUNT, COHORT_SEED, proportional=True)
    ids = {q['id'] for q in questions}
    levels = defaultdict(list)
    for q in questions:
        levels[q['level']].append(q['id'])
    shuffled = []
    for level, items in sorted(levels.items()):
        random.Random(f'{COHORT_SEED}:panels:{level}').shuffle(items)
        shuffled.extend(items)
    panels = [shuffled[i::3] for i in range(3)]
    if len(ids) != 162 or any(len(v) != COUNT for v in panels) or ids & excluded:
        raise ValueError('Invalid panel assignment')
    arrivals = make_arrivals(root/'downloads/azure-conversation.csv', panels)
    bundle.mkdir(parents=True, exist_ok=False)
    for folder in ('source', 'cluster', 'cohort'):
        (bundle/folder).mkdir()
    plan = dict(name='Three fixed budgets on recorded arrivals', seed=COHORT_SEED, model=MODEL, revision=REVISION,
                questions=questions, level_counts=dict(Counter(q['level'] for q in questions)), eligible=len(pool),
                excluded_ids=sorted(excluded), panels=panels, prompts_sha256=sha(prior/'prompts.json'),
                labels_sha256={p.name:sha(p) for p in chunks}, vote_rule=read(prior/'cohort/plan.json')['vote_rule'])
    write(bundle/'cohort/plan.json', plan)
    write(bundle/'cohort/gold.json', {q:labels[q]['gold'] for q in sorted(ids)})
    write(bundle/'arrivals.json', arrivals)
    write(bundle/'policies.json', [dict(kind='mixture', name=name, shares={action:1.}) for name, action in
                                   [(CAP, '1:0+cap@1024'), (FINAL, '1:0+final@1024')]])
    load_policies(bundle/'policies.json')
    protocol = dict(model=MODEL, revision=REVISION, questions=len(ids), questions_per_block=COUNT, serving_seeds=SEEDS,
                    actions=['1:0'], recorded_arrivals='arrivals.json', measurement_phases=4,
                    warmup_s=60, target_fraction=.05, bootstrap_draws=2000, analysis_bootstrap_draws=10000,
                    analysis_seed=20261213, relative_efficiency_margin=.05, timely_quality_margin=-.05,
                    calibration_ladder=dict(rates_rps=[1.5,2.,2.5,3.,3.5,4.,4.5,5.], diagnose_anchor=False),
                    design_sha256=sha(out/'design.md'))
    write(bundle/'protocol.json', protocol)
    for name in ('prompts.json', 'lengths.json'):
        shutil.copy2(prior/name,bundle/name)
    write(bundle/'background-prompts.json', [p for p in prompts if p['id'] not in ids])
    for p in pipeline.glob('*.py'):
        shutil.copy2(p, bundle/'source'/p.name)
    for name in ('run_dynamic_load.py', 'controller_study.py', 'run_controller_study.sbatch', 'prepare_cap_ablation.py'):
        shutil.copy2(repo/'cluster'/name, bundle/'cluster'/name)
    shutil.copy2(out/'design.md', bundle/'design.md')
    write(bundle/'provenance.json', dict(frozen_utc=datetime.now(timezone.utc).isoformat(), previous_bundle=str(prior),
                                        exclusions=sources, source=arrivals['source'], study_sha256=sha(root/'study.json')))
    write(bundle/'SHA256.json', {str(p.relative_to(bundle)):sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()})
    verify_bundle(bundle)
    for p in bundle.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    for name in ('protocol.json', 'arrivals.json', 'policies.json', 'provenance.json', 'SHA256.json'):
        shutil.copyfile(bundle/name,out/name)
    shutil.copyfile(bundle/'cohort/plan.json',out/'cohort.json')
    print('Frozen',len(ids),'questions,',len(arrivals['blocks']),'blocks, bundle',sha(bundle/'SHA256.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    prepare(read(parser.parse_args().study))
