"""Freeze matched logging controls and fresh workloads for the capacity confirmation."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import shutil
import sys

from controller_study import read, sha, verify_bundle, write
from immediate_capacity import counts_for_panel


EXACT_SEED = 20261701
EXACT_TAG = '20261701-r725-s20'
FRESH_SEEDS = (20261801, 20261802, 20261803, 20261804)
CONDITIONS = (('r700', 10), ('r700', 20), ('r725', 10))
ORDERS = ((0, 1, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0))
REPORT = Path('docs/results/2026-12-05-capacity-confirmation')


def copy_common(study, root, parent):
    verify_bundle(parent)
    repo = Path(study['repo'])
    published = repo/'docs/results/2026-12-04-immediate-capacity'
    if sha(parent/'SHA256.json') != sha(published/'SHA256.json'):
        raise ValueError('Parent archive and published manifest disagree')
    common = root/'common'
    common.mkdir()
    for group in ('cluster', 'source'):
        shutil.copytree(parent/group, common/group, copy_function=shutil.copyfile,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('admission_pacing.py', 'mixed_cache_probe.py', 'serving_host_timing.py'):
        shutil.copyfile(repo/'cluster'/name, common/'cluster'/name)
    shutil.copyfile(repo/'cluster/capacity_confirmation.py', common/'preparation.py')
    shutil.copyfile(repo/REPORT/'design.md', common/'design.md')
    return common


def freeze_lane(study, lane_name, parent, data, traces, blocks, detailed=False):
    root = Path(study['root'])
    common = root/'common'
    lane = root/lane_name
    inputs = lane/'inputs'
    (inputs/'traces').mkdir(parents=True)
    for group in ('cluster', 'source'):
        shutil.copytree(common/group, inputs/group, copy_function=os.link)
    for name in ('questions.json', 'gold.json'):
        os.link(data/name, inputs/name)
    os.link(parent/'calibration.json', inputs/'calibration.json')
    os.link(common/'design.md', inputs/'design.md')
    for block in blocks:
        name = block['tag'] + '.json'
        os.link(traces/name, inputs/'traces'/name)
    protocol = read(parent/'protocol.json')
    seed = blocks[0]['seed']
    rates = {b['load'] for b in blocks}
    panel = FRESH_SEEDS.index(seed) if seed in FRESH_SEEDS else 0
    counts = counts_for_panel(panel)
    protocol.update(blocks=blocks, seeds=[seed], loads={r:v for r,v in protocol['loads'].items() if r in rates},
                    quarter_background_counts={str(seed):{r:v for r,v in counts.items() if r in rates}})
    if detailed:
        protocol['server_command'] = [*protocol['server_command'], '--enable-logging-iteration-details']
        protocol['sample_host_cpu'] = True
    write(inputs/'protocol.json', protocol)
    write(inputs/'SHA256.json', {str(file.relative_to(inputs)):sha(file)
                                for file in sorted(inputs.rglob('*')) if file.is_file()})
    verify_bundle(inputs)
    write(lane/'study.json', dict(root=str(lane), assets=study['assets']))
    return dict(name=lane_name, input_sha256=sha(inputs/'SHA256.json'),
                trace_sha256={b['tag']:sha(inputs/'traces'/(b['tag']+'.json')) for b in blocks})


def freeze_exact(study):
    root = Path(study['root'])
    parent = Path(study['previous'])/'inputs'
    common = copy_common(study, root, parent)
    protocol = read(parent/'protocol.json')
    block, = [b for b in protocol['blocks'] if b['tag'] == EXACT_TAG]
    if block['seed'] != EXACT_SEED or block['share'] != 20 or block['load'] != 'r725':
        raise ValueError('Unexpected historical diagnostic trace')
    exact = []
    for pair in range(1, 4):
        order = ('timed', 'plain') if pair == 2 else ('plain', 'timed')
        exact.append([freeze_lane(study, f'exact-{pair}-{mode}', parent, parent,
                                  parent/'traces', [block], mode=='timed') for mode in order])
    write(root/'exact.json', dict(frozen_utc=datetime.now(timezone.utc).isoformat(), pairs=exact,
                                design_sha256=sha(common/'design.md'), parent_inputs_sha256=sha(parent/'SHA256.json'),
                                preparation_sha256=sha(common/'preparation.py')))


def ids_from_csv(path):
    with path.open(newline='') as stream:
        return {row['question'] for row in csv.DictReader(stream)}


def freeze_fresh(study):
    from cache_budget_sweep import build_traces, render_questions
    from capacity_workloads import routing_traces
    from prepare_queued_midpoint import SOURCE_SHA, cohort

    root, repo, previous, assets = (Path(study[k]) for k in ('root','repo','previous','assets'))
    common = root/'common'
    if sha(common/'preparation.py') != sha(Path(__file__)):
        raise ValueError('Exact and fresh lanes require the same preparation code')
    sys.path.insert(0, str(common/'source'))
    parent = previous/'inputs'
    verify_bundle(parent)
    pacing = Path(read(previous/'study.json')['previous'])
    followup = Path(read(pacing/'study.json')['previous'])
    queue = Path(read(followup/'study.json')['queue_parent'])
    bundle = queue/'input-bundle'
    verify_bundle(bundle)
    dataset = queue/'downloads/prm-math-train.jsonl'
    if sha(dataset) != SOURCE_SHA:
        raise ValueError('MATH source checksum mismatch')
    source = [json.loads(line) for line in dataset.read_text().splitlines()]
    math500 = read(assets/'math500.json')
    reports = repo/'docs/results'
    followup_csv = reports/'2026-12-03-capacity-followup/targets.csv'
    excluded = set(read(parent/'gold.json')) | ids_from_csv(followup_csv)
    prior = math500 + [q for q in source if q['unique_id'] in excluded]
    chosen, _, eligible = cohort(source, prior, panel_count=25, selection_seed=20261800)
    ordered = []
    for level in range(1,6):
        group = sorted(q['id'] for q in chosen if q['level']==level)
        random.Random(f'confirmation-level:{level}').shuffle(group)
        ordered.extend(group)
    panels = [ordered[i::4] for i in range(4)]
    if len(set(ordered)) != 1200 or any(len(panel)!=300 for panel in panels) or excluded.intersection(ordered):
        raise ValueError('Expected four disjoint, fresh 300-question pools')
    data = root/'fresh-data'
    (data/'traces').mkdir(parents=True)
    prompts, lengths = read(bundle/'background-prompts.json'), read(bundle/'lengths.json')
    questions, maximum = render_questions(chosen, math500, prompts, assets)
    write(data/'questions.json', questions)
    write(data/'gold.json', {q['id']:q['answer'] for q in chosen})
    lookup = {q['id']:q for q in questions}
    protocol = read(parent/'protocol.json')
    calibration = read(parent/'calibration.json')
    lanes, measured, registry = [], set(), {}
    for i, (seed, pool, order) in enumerate(zip(FRESH_SEEDS, panels, ORDERS)):
        random.Random(f'confirmation:{seed}:order').shuffle(pool)
        counts = counts_for_panel(i)
        masters = build_traces(seed, pool[:48], [lookup[q] for q in pool[:48]], prompts, lengths,
                              calibration, {rate:counts[rate] for rate in ('r700','r725')})
        for rate, master in masters.items():
            traces = routing_traces(master, pool, protocol['target_cost'])
            for share, trace in traces.items():
                if (rate, share) not in CONDITIONS:
                    continue
                tag = f'{seed}-{rate}-s{share}'
                ids = [e['question_id'] for e in trace['events'] if e['stream']=='target' and e['measured']]
                if len(ids) != len(set(ids)) or not set(ids).issubset(pool):
                    raise ValueError('A fresh workload contains missing or repeated questions')
                write(data/'traces'/(tag+'.json'), trace)
                measured.update(ids)
                registry[tag] = dict(measured_targets=len(ids), master_counts=counts[rate],
                                     measured_offers=sum(e['measured'] for e in trace['events']))
        blocks = []
        for index in order:
            rate, share = CONDITIONS[index]
            blocks.append(dict(tag=f'{seed}-{rate}-s{share}', seed=seed, load=rate, share=share, order=['immediate']))
        lanes.append(freeze_lane(study, f'fresh-{i+1}', parent, data, data/'traces', blocks))
    older = {p.parent.name:len(measured & ids_from_csv(p)) for p in sorted(reports.glob('2026-12-*/targets.csv'))}
    if measured & excluded or measured & {q['unique_id'] for q in math500}:
        raise ValueError('A measured target overlaps the excluded campaigns')
    write(root/'fresh.json', dict(frozen_utc=datetime.now(timezone.utc).isoformat(), lanes=lanes, seeds=FRESH_SEEDS,
            design_sha256=sha(common/'design.md'), preparation_sha256=sha(common/'preparation.py'),
            math_source_sha256=SOURCE_SHA, selection_seed=20261800, eligible=eligible, reserved=len(chosen),
            distinct_measured_targets=len(measured), earlier_measured_id_overlap=older,
            maximum_direct_prompt_tokens=maximum, prior_targets_sha256=sha(followup_csv),
            questions_by_seed=dict(zip(FRESH_SEEDS, panels)), traces=registry))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['exact', 'fresh'])
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    (freeze_exact if args.stage == 'exact' else freeze_fresh)(read(args.study))
