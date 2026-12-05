"""Freeze and run the matched cache-size and output-budget experiment."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import random
import shutil
import sys

from controller_study import read, sha, verify_bundle, write
from prepare_queued_midpoint import SOURCE_SHA, arrival_block, cohort
from run_dynamic_load import REVISION, gpu_hardware


SEEDS = list(range(20261501, 20261505))
LOADS = {'low': (200, 69), 'medium': (300, 104), 'high': (399, 138)}
CONDITIONS = [(1, 2048), (2, 2048), (1, 1536), (2, 1536)]
PREP_SEED = 20261500
SOURCE_MODULES = ('cache_budget_sweep', 'mixed_cache_probe', 'prepare_queued_midpoint', 'pressure_workload',
                  'pressure_followup', 'controller_study', 'controller_report', 'run_dynamic_load',
                  'analyze_queue_outcomes', 'report_pressure_followup', 'report_cap_ablation',
                  'report_midpoint', 'report_queued_midpoint')


def blocks():
    output = []
    for turn in range(3):
        for panel, seed in enumerate(SEEDS):
            load_index = (panel + turn) % len(LOADS)
            shift = (panel + load_index) % len(CONDITIONS)
            ordered = [CONDITIONS[(i + shift) % 4] for i in (0, 1, 3, 2)]
            output.append(dict(seed=seed, load=list(LOADS)[load_index], order=ordered))
    return output


def build_traces(seed, panel, questions, prompts, lengths, calibration, loads=LOADS):
    from recorded_arrivals import recorded_block, recorded_phases

    order = [[0, 0], [1, 0]]
    layout = arrival_block(seed, panel, 145, order, 0, background_scale=1.375)
    plan = dict(blocks={str(seed): layout}, targets_per_block=48, measurement_intervals=4,
                source=dict(name='Two square-wave cycles with nested matched background arrivals'))
    warmup, duration = 45., 200.
    light = calibration['light_rate_rps']
    context = dict(recorded_arrivals=plan, schedules={'recorded': recorded_phases(light, warmup, duration, 4)},
                   duration=duration, budget=calibration['reference_budget'], background=prompts, lengths=lengths,
                   actions=[(1, 0)], by_name={}, rates={'light': light}, questions=questions, target_rate=48/duration)
    high, _ = recorded_block(context, seed, warmup)
    quarter_ids = []
    for i in range(4):
        ids = [e['id'] for e in high['events']
               if e['stream']=='background' and e['phase']==f'interval-{i+1}']
        if len(ids) != LOADS['high'][i % 2]:
            raise ValueError('High-load count differs from the original pressure waveform')
        random.Random(f'{seed}:thin:{i}').shuffle(ids)
        quarter_ids.append(ids)
    traces = {}
    for load, counts in loads.items():
        quarter_counts = tuple(counts) * 2 if len(counts) == 2 else tuple(counts)
        if len(quarter_counts) != 4 or any(not isinstance(count, int) or not 1 <= count <= limit
                                              for count,limit in zip(quarter_counts, LOADS['high']*2)):
            raise ValueError('Background counts outside the master arrival stream')
        keep = {e for ids,count in zip(quarter_ids,quarter_counts) for e in ids[:count]}
        events = [e for e in high['events'] if not e['measured'] or e['stream']=='target' or e['id'] in keep]
        traces[load] = dict(high, events=events, load_level=load)
    return traces


def render_questions(chosen, existing, prompts, assets):
    from transformers import AutoTokenizer

    by_id = {r['unique_id']:r['problem'] for r in existing}
    tokenizer = AutoTokenizer.from_pretrained(assets/'hf-cache/hub/models--Qwen--Qwen3-1.7B/snapshots'/REVISION,
                                               local_files_only=True)
    template = prompts[0]['nothinking'].split('<|im_start|>user\n',1)[1].split(by_id[prompts[0]['id']],1)[0]
    def render(problem, thinking):
        return tokenizer.apply_chat_template([dict(role='user', content=template+problem)], tokenize=False,
                                             add_generation_prompt=True, enable_thinking=thinking)
    for q in prompts:
        if any(render(by_id[q['id']], flag) != q[key] for flag,key in [(True,'thinking'),(False,'nothinking')]):
            raise ValueError('Prompt template differs from the previous study')
    questions = [dict(id=r['id'], level=r['level'], subject=r['subject'], thinking=render(r['problem'],True),
                      nothinking=render(r['problem'],False)) for r in chosen]
    maximum = max(len(tokenizer.encode(q['nothinking'],add_special_tokens=False)) for q in questions)
    if maximum+2048 > 5120:
        raise ValueError('Selected target exceeds the model context')
    return questions, maximum


def prepare(study):
    root, output = (Path(study[key]) for key in ('root','curated_output'))
    old = Path(study['parent'])
    reference = old/'input-bundle'
    verify_bundle(reference)
    verify_bundle(old/'followup/inputs')
    sys.path.insert(0, str(reference/'source'))
    assets = Path(study['assets'])
    dataset = old/'downloads/prm-math-train.jsonl'
    if sha(dataset) != SOURCE_SHA:
        raise ValueError('Original MATH source differs from the archived input')
    source = [json.loads(line) for line in dataset.read_text().splitlines()]
    existing = read(assets/'math500.json')
    used_ids = set(read(reference/'cohort/gold.json'))
    used = existing + [r for r in source if r['unique_id'] in used_ids]
    if len(used) != 980:
        raise ValueError('Prior cohorts are missing')
    chosen, panels, eligible = cohort(source, used, panel_count=len(SEEDS), selection_seed=PREP_SEED)
    prompts = read(reference/'background-prompts.json')
    lengths = read(reference/'lengths.json')
    questions, maximum = render_questions(chosen, existing, prompts, assets)
    inputs = root/'inputs'
    inputs.mkdir(); (inputs/'traces').mkdir(); (inputs/'cluster').mkdir()
    shutil.copytree(reference/'source',inputs/'source',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in SOURCE_MODULES:
        shutil.copyfile(Path(__file__).parent/(name+'.py'),inputs/'cluster'/(name+'.py'))
    shutil.copyfile(output/'design.md',inputs/'design.md')
    calibration = read(old/'followup/inputs/calibration.json')
    write(inputs/'questions.json',questions)
    write(inputs/'gold.json',{r['id']:r['answer'] for r in chosen})
    write(inputs/'calibration.json',calibration)
    write(inputs/'policies.json',[dict(kind='mixture',name=str(b),shares={a:1.})
                                  for b,a in [(1536,'1:0+cap@1536'),(2048,'1:0')]])
    for seed,panel in zip(SEEDS,panels):
        for name,trace in build_traces(seed,panel,questions,prompts,lengths,calibration).items():
            write(inputs/'traces'/f'{seed}-{name}.json',trace)
    provenance = dict(selection_seed=PREP_SEED, serving_seeds=SEEDS, eligible_after_exclusions=eligible,
                      max_prompt_tokens=maximum, excluded_previous=sorted(used_ids), math500_sha256=sha(assets/'math500.json'),
                      dataset=read(old/'downloads/prm-source.json'), frozen_utc=datetime.now(timezone.utc).isoformat(),
                      questions_by_seed=dict(zip(SEEDS,panels)), level_counts=dict(Counter(q['level'] for q in questions)),
                      previous_bundle_sha256=sha(reference/'SHA256.json'),previous_calibration_sha256=sha(old/'followup/inputs/calibration.json'))
    protocol = dict(loads=LOADS, blocks=blocks(), cache_tokens=[55664,111328],
                    deadline_s=calibration['latency_targets_s'][-1], bootstrap_seed=20261511, bootstrap_draws=10000,
                    server_command=read(old/'followup/inputs/protocol.json')['server_command'])
    write(inputs/'protocol.json',protocol)
    write(inputs/'provenance.json',provenance)
    write(inputs/'SHA256.json',{str(f.relative_to(inputs)):sha(f) for f in sorted(inputs.rglob('*')) if f.is_file()})
    verify_bundle(inputs)
    for name in ('SHA256.json','protocol.json','provenance.json'):
        shutil.copyfile(inputs/name,output/name)
    for f in inputs.rglob('*'):
        if f.is_file(): f.chmod(0o444)
    print(f'Froze {len(questions)} fresh questions, 12 traces, and 48 cells from {eligible} eligible questions.')


def run(study):
    from mixed_cache_probe import measure
    from pressure_followup import server

    root, assets = Path(study['root']), Path(study['assets'])
    inputs = root/'inputs'
    verify_bundle(inputs)
    sys.path.insert(0,str(inputs/'source'))
    job = os.environ['SLURM_JOB_ID']
    os.environ.update(HF_HOME=str(assets/'hf-cache'),HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',
                      TOKENIZERS_PARALLELISM='false',VLLM_NO_USAGE_STATS='1',DO_NOT_TRACK='1',
                      VLLM_USE_FLASHINFER_SAMPLER='0',PYTHONDONTWRITEBYTECODE='1')
    os.environ['PATH'] = str(assets/'gpu-env/bin')+os.pathsep+os.environ.get('PATH','')
    import torch
    from load_policy import load_policies
    from matched_real_answers import load_tokenizer
    if torch.cuda.device_count() != 1:
        raise ValueError('Expected one allocated GPU')
    hardware = gpu_hardware(torch.cuda.get_device_properties(0))
    if 'L40S' not in hardware['gpu']:
        raise ValueError('Allocation did not supply the registered L40S')
    os.environ['LATTE_GPU_UUID'] = hardware['uuid']
    protocol = read(inputs/'protocol.json')
    cal, questions = read(inputs/'calibration.json'), read(inputs/'questions.json')
    policies = {int(p.name):p for p in load_policies(inputs/'policies.json')[1]}
    tokenizer = load_tokenizer()
    seal = sha(inputs/'SHA256.json')
    lock = (root/'run.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
    session = root/('job-'+job); session.mkdir()
    write(session/'hardware.json',hardware)
    out = root/'blocks'; out.mkdir(exist_ok=True)
    state = dict(job=job,status='running',completed=[],hardware=hardware['uuid'],inputs_sha256=seal)
    write(session/'state.json',state)
    try:
        for entry in protocol['blocks']:
            tag = f"{entry['seed']}-{entry['load']}"
            directory = out/tag; directory.mkdir(exist_ok=True)
            done = directory/'done.json'
            if done.is_file():
                stamp = read(done)
                if stamp['inputs_sha256'] != seal or stamp['order'] != entry['order']:
                    raise ValueError(f'Completed block {tag} has a different protocol')
                continue
            attempt = directory/('job-'+job); attempt.mkdir()
            trace = read(inputs/'traces'/(tag+'.json'))
            for factor,budget in entry['order']:
                name = f'x{factor}-{budget}'
                state.update(block=tag,cell=name)
                write(session/'state.json',state)
                with server(protocol['server_command'],factor,attempt/(name+'-server')) as url:
                    measure(url,trace,questions,tokenizer,policies[budget],cal,attempt/name)
                print('Completed',tag,name,flush=True)
            write(done,dict(job=job,uuid=hardware['uuid'],order=entry['order'],inputs_sha256=seal,
                            trace_sha256=sha(inputs/'traces'/(tag+'.json'))))
            state['completed'].append(tag)
        state.update(status='complete',block=None,cell=None)
    except BaseException as exc:
        state.update(status='failed',error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        write(session/'state.json',state)
        lock.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','run'])
    parser.add_argument('study',type=Path)
    args = parser.parse_args()
    (prepare if args.command=='prepare' else run)(read(args.study))
