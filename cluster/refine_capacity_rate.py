"""Prepare the paired 7.00 and 7.12 requests/s follow-up on new arrival seeds."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import random
import shutil
import sys

from cache_budget_sweep import build_traces
from capacity_workloads import routing_traces
from controller_study import read, sha, verify_bundle, write


RATES = {'r700': (350, 121), 'r712': (356, 123)}
SEEDS = (20261901, 20261902, 20261903, 20261904)


def prepare(study):
    root, previous, output = (Path(study[k]) for k in ('root', 'previous', 'curated_output'))
    parent = read(previous/'study.json')
    verified = read(previous/'verified-results/verification.json')
    if verified['status'] != 'verified' or {(c['load'], c['share']): c['fresh_passes']
            for c in verified['conditions']} != {('r700', 10): 16, ('r700', 20): 16, ('r725', 10): 13}:
        raise ValueError('The verified parent results differ from the registered starting point')
    registry = read(previous/'fresh.json')
    original = read(Path(parent['previous'])/'study.json')
    pacing = read(Path(original['previous'])/'study.json')
    followup = read(Path(pacing['previous'])/'study.json')
    source = Path(followup['queue_parent'])/'input-bundle'
    verify_bundle(source)
    prompts = read(source/'background-prompts.json')
    lengths = read(source/'lengths.json')
    sys.path.insert(0, str(previous/'fresh-1/inputs/source'))
    shutil.copyfile(output/'design.md', root/'design.md')
    shutil.copyfile(Path(__file__), root/'preparation.py')
    lanes = []
    measured_questions = set()
    for index, seed in enumerate(SEEDS):
        parent_lane = registry['lanes'][index]
        parent_inputs = previous/parent_lane['name']/'inputs'
        verify_bundle(parent_inputs)
        if sha(parent_inputs/'SHA256.json') != parent_lane['input_sha256']:
            raise ValueError('Parent lane inputs differ from their receipt')
        lane = root/f'pair-{index+1}'
        inputs = lane/'inputs'
        (inputs/'traces').mkdir(parents=True)
        for group in ('cluster', 'source'):
            shutil.copytree(parent_inputs/group, inputs/group, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ('questions.json', 'gold.json', 'calibration.json'):
            shutil.copyfile(parent_inputs/name, inputs/name)
        shutil.copyfile(root/'design.md', inputs/'design.md')
        protocol = read(parent_inputs/'protocol.json')
        old_seed, = protocol['seeds']
        pool = registry['questions_by_seed'][str(old_seed)].copy()
        random.Random(f'rate-refinement:{seed}').shuffle(pool)
        questions = {q['id']:q for q in read(inputs/'questions.json')}
        masters = build_traces(seed, pool[:48], [questions[q] for q in pool[:48]], prompts, lengths,
                              read(inputs/'calibration.json'), RATES)
        rate_order = list(RATES) if index in (0, 3) else list(reversed(RATES))
        blocks, traces, local_ids = [], {}, set()
        for rate in rate_order:
            master = masters[rate]
            trace = routing_traces(master, pool, protocol['target_cost'])[10]
            tag = f'{seed}-{rate}-s10'
            path = inputs/'traces'/(tag+'.json')
            write(path, trace)
            offered = [r for r in trace['events'] if r['measured']]
            ids = [r['question_id'] for r in offered if r['stream']=='target']
            counts = [sum(e['stream']=='background' and e['phase']==f'interval-{i+1}'
                          for e in master['events']) for i in range(4)]
            if counts != list(RATES[rate])*2 or len(ids) != len(set(ids)) or set(ids)-set(pool):
                raise ValueError('Unexpected background master or target panel')
            blocks.append(dict(seed=seed, tag=tag, load=rate, share=10, order=['immediate']))
            traces[tag] = dict(sha256=sha(path), measured=len(offered), targets=len(ids), master_counts=counts)
            local_ids.update(ids)
        if local_ids & measured_questions:
            raise ValueError('Repeated question across arrival panels')
        measured_questions.update(local_ids)
        protocol.update(blocks=blocks, seeds=[seed],
                        loads={r:dict(reference_peak_rps=n[0]/50, reference_recovery_rps=n[1]/50) for r,n in RATES.items()},
                        quarter_background_counts={str(seed):{r:list(n)*2 for r,n in RATES.items()}})
        write(inputs/'protocol.json', protocol)
        write(inputs/'SHA256.json', {str(p.relative_to(inputs)):sha(p) for p in sorted(inputs.rglob('*')) if p.is_file()})
        verify_bundle(inputs)
        write(lane/'study.json', dict(root=str(lane), assets=study['assets']))
        lanes.append(dict(name=lane.name, seed=seed, previous_pool_seed=old_seed, parent_inputs_sha256=parent_lane['input_sha256'],
                          order=rate_order, input_sha256=sha(inputs/'SHA256.json'), traces=traces))
    write(root/'protocol.json', dict(registered_utc=datetime.now(timezone.utc).isoformat(), design_sha256=sha(root/'design.md'),
          preparation_sha256=sha(root/'preparation.py'), parent_verified_sha256=sha(previous/'verified-results/verification.json'),
          lanes=lanes, distinct_questions=len(measured_questions), deadline_s=protocol['deadline_s']))
    print(f'Froze four pairs with {len(measured_questions)} distinct questions.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    prepare(read(parser.parse_args().study))
