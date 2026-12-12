"""Freeze and run the paired original-offer admission pacing experiment."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import random
import shutil
import sys

from controller_study import read, sha, verify_bundle, write


SEEDS = list(range(20261701, 20261705))
LOADS = {'r750': (375, 130), 'r798': (399, 138)}
POLICIES = {'immediate': None, 'pace7250': 7250, 'pace6500': 6500}


def release_times(trace, rate, target_cost):
    """Online-equivalent FIFO token bucket, initially full at measurement start."""
    if rate is not None and (not math.isfinite(rate) or rate <= 0):
        raise ValueError('Refill rate must be finite and positive')
    credit = rate
    last = trace['warmup_s']
    previous_offer = 0.
    releases = []
    for event in trace['events']:
        offer = event['at_s']
        if not math.isfinite(offer) or offer < previous_offer:
            raise ValueError('Offers must be ordered and finite')
        previous_offer = offer
        if not event['measured'] or rate is None:
            releases.append(offer)
            continue
        if offer < trace['warmup_s']:
            raise ValueError('Measured offer precedes warmup boundary')
        cost = target_cost if event['stream'] == 'target' else event['lengths']['1024'][0]
        if not math.isfinite(cost) or not 0 < cost <= rate:
            raise ValueError('Request cost must fit in one full bucket')
        release = max(last, offer)
        credit = min(rate, credit + rate * (release-last))
        if cost > credit:
            release += (cost-credit) / rate
            credit = 0.
        else:
            credit -= cost
        releases.append(release)
        last = release
    return releases


def block_order():
    conditions = [('r798', 10), ('r750', 20), ('r798', 20), ('r750', 10)]
    arms = list(POLICIES)
    blocks = []
    for turn in range(4):
        for panel, seed in enumerate(SEEDS):
            condition = (turn + panel) % 4
            load, share = conditions[condition]
            first = (condition + panel) % 3
            direction = 1 if (panel + condition) % 2 == 0 else -1
            order = [arms[(first + direction*j) % 3] for j in range(3)]
            tag = f'{seed}-{load}-s{share}'
            blocks.append(dict(tag=tag, seed=seed, load=load, share=share, order=order))
    return blocks


def freeze(study):
    from cache_budget_sweep import build_traces, render_questions
    from capacity_workloads import routing_traces
    from prepare_queued_midpoint import SOURCE_SHA, cohort

    repo, root, previous, assets, output = (Path(study[k]) for k in ('repo','root','previous','assets','curated_output'))
    inp = root/'inputs'
    inp.mkdir()
    prior = previous/'inputs'
    verify_bundle(prior)
    ancestor = Path(read(previous/'study.json')['queue_parent'])
    base = ancestor/'input-bundle'
    verify_bundle(base)
    sys.path.insert(0, str(prior/'source'))
    dataset = ancestor/'downloads/prm-math-train.jsonl'
    if sha(dataset) != SOURCE_SHA:
        raise ValueError('Archived MATH source differs')
    source = [json.loads(line) for line in dataset.read_text().splitlines()]
    math500 = read(assets/'math500.json')
    prior_ids = set(read(prior/'provenance.json')['prior_ids']) | set(read(prior/'gold.json'))
    excluded = math500 + [r for r in source if r['unique_id'] in prior_ids]
    chosen, mini, eligible = cohort(source, excluded, panel_count=32, selection_seed=20261700)
    prompts, lengths = read(base/'background-prompts.json'), read(base/'lengths.json')
    questions, maximum = render_questions(chosen, math500, prompts, assets)
    lookup = {q['id']: q for q in questions}
    cal = read(prior/'calibration.json')
    previous_protocol = read(prior/'protocol.json')
    target_cost = previous_protocol['predicted_target_tokens']
    if target_cost != 709.3125:
        raise ValueError('Different historical target-cost estimate')
    (inp/'traces').mkdir()
    pools = {}
    used = set()
    preflight = []
    for panel, seed in enumerate(SEEDS):
        pool = []
        for i in range(8):
            group = list(mini[i*4+panel])
            random.Random(f'{seed}:{i}:pacing').shuffle(group)
            pool.extend(group)
        pools[seed] = pool
        masters = build_traces(seed, pool[:48], [lookup[q] for q in pool[:48]], prompts, lengths, cal, LOADS)
        for load, master in masters.items():
            for share, trace in routing_traces(master, pool, target_cost).items():
                tag = f'{seed}-{load}-s{share}'
                write(inp/'traces'/(tag+'.json'), trace)
                targets = [e['question_id'] for e in trace['events'] if e['measured'] and e['stream']=='target']
                used.update(targets)
                for arm, rate in POLICIES.items():
                    releases = release_times(trace, rate, target_cost)
                    waits = sorted(r-e['at_s'] for r,e in zip(releases,trace['events']) if e['measured'])
                    preflight.append(dict(tag=tag, arm=arm, offered=len(waits), targets=len(targets),
                        p95_planned_wait_s=waits[math.ceil(.95*len(waits))-1], max_planned_wait_s=max(waits)))
    if len({q for pool in pools.values() for q in pool}) != 1536 or used & prior_ids:
        raise ValueError('Fresh panel identity mismatch')
    for part in ['source','cluster']:
        shutil.copytree(prior/part, inp/part, copy_function=shutil.copyfile,
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copyfile(repo/'tcr_pipeline_full/tcr_pipeline/matched_serving.py', inp/'source/matched_serving.py')
    for name in ['admission_pacing','capacity_workloads','mixed_cache_probe']:
        shutil.copyfile(repo/'cluster'/f'{name}.py', inp/'cluster'/f'{name}.py')
    shutil.copyfile(output/'design.md', inp/'design.md')
    write(inp/'questions.json', questions)
    write(inp/'gold.json', {r['id']:r['answer'] for r in chosen})
    write(inp/'calibration.json', cal)
    protocol = dict(seeds=SEEDS, loads=LOADS, policies=POLICIES, blocks=block_order(),
        deadline_s=previous_protocol['deadline_s'], target_cost=target_cost, target_cap=2048,
        cache_tokens=111328, cache_bytes=12767985664, server_command=previous_protocol['server_command'],
        bootstrap_draws=10000, bootstrap_seed=20261777)
    write(inp/'protocol.json', protocol)
    write(inp/'schedule-check.json', preflight)
    write(inp/'provenance.json', dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
        prior_manifest_sha256=sha(prior/'SHA256.json'), math_source_sha256=SOURCE_SHA, math500_sha256=sha(assets/'math500.json'),
        prior_reserved=len(excluded), eligible=eligible, selection_seed=20261700, reserved=len(questions),
        distinct_measured_targets=len(used), maximum_prompt_tokens=maximum, questions_by_seed=pools))
    write(inp/'SHA256.json', {str(f.relative_to(inp)):sha(f) for f in sorted(inp.rglob('*')) if f.is_file()})
    verify_bundle(inp)
    for name in ['protocol.json','provenance.json','SHA256.json','schedule-check.json']:
        shutil.copyfile(inp/name, output/name)
    for path in inp.rglob('*'):
        if path.is_file():
            path.chmod(0o444)
    print(f'Froze 16 matched blocks, 48 cells and {len(used)} unique target questions.', flush=True)


def run(study):
    from mixed_cache_probe import measure
    from pressure_followup import server
    from run_dynamic_load import gpu_hardware

    root, assets = Path(study['root']), Path(study['assets'])
    inp = root/'inputs'
    verify_bundle(inp)
    protocol = read(inp/'protocol.json')
    seal = sha(inp/'SHA256.json')
    sys.path.insert(0, str(inp/'source'))
    os.environ.update(HF_HOME=str(assets/'hf-cache'), HF_HUB_OFFLINE='1', HF_DATASETS_OFFLINE='1',
        TOKENIZERS_PARALLELISM='false', VLLM_NO_USAGE_STATS='1', DO_NOT_TRACK='1', VLLM_USE_FLASHINFER_SAMPLER='0')
    os.environ['PATH'] = str(assets/'gpu-env/bin') + os.pathsep + os.environ['PATH']
    import torch
    import vllm
    from load_policy import Mixture
    from matched_real_answers import load_tokenizer
    if torch.cuda.device_count() != 1:
        raise ValueError('Expected exactly one allocated GPU')
    hw = gpu_hardware(torch.cuda.get_device_properties(0))
    if 'L40S' not in hw['gpu']:
        raise ValueError('Wrong GPU family')
    hw.update(kv_cache_tokens_requested=protocol['cache_tokens'], kv_cache_memory_bytes=protocol['cache_bytes'],
              vllm_version=vllm.__version__, python=sys.version)
    os.environ['LATTE_GPU_UUID'] = hw['uuid']
    job = os.environ['SLURM_JOB_ID']
    session = root/('job-'+job)
    session.mkdir()
    write(session/'hardware.json', hw)
    questions, cal = read(inp/'questions.json'), read(inp/'calibration.json')
    tokenizer = load_tokenizer()
    policy = Mixture(dict(name='2048', shares={'1:0':1.}))
    blocks = root/'blocks'
    blocks.mkdir(exist_ok=True)
    state = dict(status='running', job=job, uuid=hw['uuid'])
    with (root/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            for block in protocol['blocks']:
                base = blocks/block['tag']
                base.mkdir(exist_ok=True)
                done = base/'done.json'
                if done.exists():
                    receipt = read(done)
                    if receipt['block'] != block or receipt['inputs_sha256'] != seal:
                        raise ValueError('Existing block differs from the registered inputs')
                    continue
                trace = read(inp/'traces'/(block['tag']+'.json'))
                attempt = base/('job-'+job)
                attempt.mkdir()
                for arm in block['order']:
                    state.update(block=block['tag'], arm=arm)
                    write(session/'state.json', state)
                    offsets = release_times(trace, protocol['policies'][arm], protocol['target_cost'])
                    server_dir = attempt/(arm+'-server')
                    with server(protocol['server_command'], 2, server_dir) as url:
                        host_log = server_dir/'server.log' if protocol.get('sample_host_cpu') else None
                        measure(url, trace, questions, tokenizer, policy, cal, attempt/arm,
                                admission_offsets=offsets, host_log=host_log)
                    print('Completed', block['tag'], arm, flush=True)
                write(done, dict(block=block, job=job, uuid=hw['uuid'], inputs_sha256=seal))
            state.update(status='complete', block=None, arm=None)
        except BaseException as exc:
            state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            write(session/'state.json', state)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['freeze','run'])
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    (freeze if args.action == 'freeze' else run)(read(args.study))
