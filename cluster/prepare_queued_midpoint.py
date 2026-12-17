"""Freeze the independent MATH cohort, queue interventions, and matched assignment orders."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import sys

from controller_study import read, write, sha, verify_bundle
from run_dynamic_load import MODEL, REVISION

COUNT = 48
COHORT_SEED = 20261231
SEEDS = list(range(20261301, 20261311))
PILOTS = [20261291, 20261292]
LEVELS = [130, 145, 160, 175]
CAP = '1:0+cap@1536'
ARMS = [[0, 0], [1, 0], 'midpoint-cap', 'queue-midpoint', 'blind-midpoint']
SOURCE_SHA = '90d96daeac3fe343ebb1e22ce93dd99690f75983e957f88de42f87cffe1e8076'


def cell_orders():
    first = [0, 1, 4, 2, 3]
    rotations = [[ARMS[(i+j) % 5] for i in first] for j in range(5)]
    return rotations + [r[::-1] for r in rotations]


def cohort(source, prior, panel_count=len(SEEDS), selection_seed=COHORT_SEED, panel_size=COUNT):
    from matched_real_answers import select_questions
    normalize = lambda v: ''.join(v.casefold().split())
    seen = {normalize(r['problem']) for r in prior}
    old_ids = {r['unique_id'] for r in prior}
    pool = []
    for v in sorted(source, key=lambda r:r['unique_id']):
        q = v['unique_id']
        normalized = normalize(v['problem'])
        if not q.startswith('test/') or q in old_ids or normalized in seen:
            continue
        if not isinstance(v['answer'],str) or not v['answer'].strip():
            continue
        seen.add(normalized)
        pool.append(dict(id=q, problem=v['problem'], level=int(v['level']), subject=v['subject'], answer=v['answer']))
    chosen = select_questions(pool, panel_count*panel_size, selection_seed, proportional=True)
    ordered = []
    for level in range(1,6):
        group = sorted(v['id'] for v in chosen if v['level']==level)
        random.Random(f'{selection_seed}:level:{level}').shuffle(group)
        ordered.extend(group)
    panels = [ordered[i::panel_count] for i in range(panel_count)]
    assert all(len(p)==panel_size for p in panels)
    return chosen, panels, len(pool)


def arrival_block(seed, ids, strength, order, panel, background_scale=1.):
    rng = random.Random(f'queue-midpoint:{seed}:targets')
    ids = list(ids)
    rng.shuffle(ids)
    slots = []
    for i in range(4):
        n = round((strength * 2 if i%2==0 else 100)*background_scale)
        # The candidate waveforms share all recovery arrivals and nested pressure arrival streams.
        bg = random.Random(f'queue-midpoint:{seed}:background:{i}')
        slots.extend(((i+bg.random())/4,None) for _ in range(n))
        for j in range(12):
            slots.append(((i+(j+rng.random())/12)/4,ids[i*12+j]))
    slots.sort(key=lambda x:x[0])
    return dict(panel=panel, order=order, arrivals=slots)


def prepare(study):
    root, out, bundle, assets, previous = (Path(study[k]) for k in ('root','curated_output','bundle','assets','previous_bundle'))
    pipeline=Path(study['repo'])/'tcr_pipeline_full/tcr_pipeline'
    sys.path.insert(0,str(pipeline))
    from transformers import AutoTokenizer
    from load_policy import load_policies

    dataset=root/'downloads/prm-math-train.jsonl'
    if sha(dataset)!=SOURCE_SHA:
        raise ValueError('Incorrect PRM800K source checksum')
    old=read(assets/'math500.json')
    assert len(old)==500
    historical=read(previous/'prompts.json')
    by_old={r['unique_id']:r for r in old}
    if {r['id'] for r in historical} != by_old.keys():
        raise ValueError('Cached MATH-500 cohort and background prompts differ')
    chosen,panels,eligible=cohort([json.loads(s) for s in dataset.read_text().splitlines()],old)
    tokenizer=AutoTokenizer.from_pretrained(str(assets/'hf-cache/hub/models--Qwen--Qwen3-1.7B/snapshots'/REVISION),local_files_only=True)
    template=historical[0]['nothinking'].split('<|im_start|>user\n',1)[1].split(by_old[historical[0]['id']]['problem'],1)[0]
    def prompt(problem,thinking):
        return tokenizer.apply_chat_template([dict(role='user',content=template+problem)],tokenize=False,add_generation_prompt=True,enable_thinking=thinking)
    for r in historical:
        if any(prompt(by_old[r['id']]['problem'],v)!=r[k] for k,v in [('thinking',True),('nothinking',False)]):
            raise ValueError('Tokenization template differs from the previous study')
    questions=[dict(id=r['id'],level=r['level'],subject=r['subject'],thinking=prompt(r['problem'],True),
                    nothinking=prompt(r['problem'],False)) for r in chosen]
    prompt_lengths=[len(tokenizer.encode(q['nothinking'],add_special_tokens=False)) for q in questions]
    if max(prompt_lengths)+2048>5120:
        raise ValueError('Selected prompt exceeds the service context')
    bundle.mkdir(parents=True,exist_ok=False)
    (bundle/'cohort').mkdir()
    (bundle/'source').mkdir()
    (bundle/'cluster').mkdir()
    for f in pipeline.glob('*.py'):
        shutil.copy2(f,bundle/'source'/f.name)
    for name in ('controller_study.py','run_dynamic_load.py','run_controller_study.sbatch','prepare_queued_midpoint.py','pressure_workload.py'):
        shutil.copy2(Path(study['repo'])/'cluster'/name,bundle/'cluster'/name)
    for name in ('prompts.json','lengths.json'):
        shutil.copy2(previous/name,bundle/name)
    shutil.copy2(previous/'prompts.json',bundle/'background-prompts.json')
    write(bundle/'cohort/plan.json',dict(name='Independent original MATH test problems',seed=COHORT_SEED,model=MODEL,
          revision=REVISION,questions=questions,panels=panels,level_counts=dict(Counter(q['level'] for q in questions)),
          vote_rule=read(previous/'cohort/plan.json')['vote_rule']))
    write(bundle/'cohort/gold.json',{r['id']:r['answer'] for r in chosen})
    policies=[dict(kind='mixture',name='midpoint-cap',shares={CAP:1.})]
    policies += [dict(kind='quota',mode=m,name=n,limited_count=16,standard='1:0',limited=CAP,max_signal_age_s=5) for m,n in [('queue','queue-midpoint'),('blind','blind-midpoint')]]
    write(bundle/'policies.json',policies)
    load_policies(bundle/'policies.json')
    choices=[]
    orders=cell_orders()
    for level in LEVELS:
        name=f'arrivals-{level}.json'
        blocks={seed:arrival_block(seed,panels[i],level,orders[i],i+1) for i,seed in enumerate(SEEDS)}
        blocks.update({seed:arrival_block(seed,panels[0],level,orders[0],0) for seed in PILOTS})
        write(bundle/name,dict(source=dict(name='Seeded pressure and recovery workload',high_multiplier=level/100,low_multiplier=.5),
              targets_per_block=COUNT,measurement_intervals=4,blocks=blocks))
        choices.append(dict(layout=name,high_multiplier=level/100))
    shutil.copy2(out/'design.md',bundle/'design.md')
    protocol=dict(model=MODEL,revision=REVISION,questions=len(questions),questions_per_block=COUNT,serving_seeds=SEEDS,
                  actions=['1:0'],pressure_qualification=dict(candidates=choices,seeds=PILOTS),measurement_phases=4,
                  warmup_s=45,target_fraction=.06,bootstrap_draws=1000,analysis_bootstrap_draws=10000,analysis_seed=20261232,
                  relative_efficiency_margin=.05,timely_quality_margin=-.05,calibration_ladder=dict(rates_rps=[1.5,2.,2.5,3.,3.5,4.,4.5,5.],diagnose_anchor=False),
                  design_sha256=sha(bundle/'design.md'))
    if 'calibration_by_gpu' in study:
        protocol.update(calibration_by_gpu=study['calibration_by_gpu'],target_reference_ceiling=study['target_reference_ceiling'])
    write(bundle/'protocol.json',protocol)
    write(bundle/'provenance.json',dict(frozen_utc=datetime.now(timezone.utc).isoformat(),dataset=read(root/'downloads/prm-source.json'),
          eligible_deduplicated=eligible,prior_math500_sha256=sha(assets/'math500.json'),both_templates_checked=500,
          maximum_direct_prompt_tokens=max(prompt_lengths),prior_bundle_sha256=sha(previous/'SHA256.json'),gold_sha256=sha(bundle/'cohort/gold.json')))
    write(bundle/'SHA256.json',{str(f.relative_to(bundle)):sha(f) for f in sorted(bundle.rglob('*')) if f.is_file()})
    verify_bundle(bundle)
    for f in bundle.rglob('*'):
        if f.is_file():f.chmod(0o444)
    for name in ('SHA256.json','policies.json','protocol.json','provenance.json'):shutil.copyfile(bundle/name,out/name)
    write(out/'cohort.json',dict(panels=panels,questions=[{k:q[k] for k in ('id','level','subject')} for q in questions],
                                 level_counts=dict(Counter(q['level'] for q in questions)),cohort_sha256=sha(bundle/'cohort/plan.json')))
    print('Frozen',len(questions),'questions from',eligible,'eligible, maximum prompt tokens',max(prompt_lengths),sha(bundle/'SHA256.json'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('study',type=Path)
    prepare(read(p.parse_args().study))
