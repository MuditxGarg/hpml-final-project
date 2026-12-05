"""Freeze the new MATH pools, capacity traces, and follow-up decision rules."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import sys

from cache_budget_sweep import SOURCE_MODULES, build_traces, render_questions
from controller_study import read, sha, verify_bundle, write
from prepare_queued_midpoint import SOURCE_SHA, cohort


RATES = {'r650': (325,112), 'r700': (350,121), 'r750': (375,130)}
ALL_RATES = dict(RATES, r798=(399,138))
BOUNDARY = list(range(20261601,20261605))
BURST = list(range(20261611,20261615))
ROUTING = list(range(20261621,20261625))


def freeze(study):
    root, prev, parent, assets, out = (Path(study[k]) for k in ('root','previous','queue_parent','assets','curated_output'))
    old = parent/'input-bundle'
    for bundle in [old, prev/'inputs', parent/'followup/inputs']:
        verify_bundle(bundle)
    sys.path.insert(0,str(old/'source'))
    source_file = parent/'downloads/prm-math-train.jsonl'
    if sha(source_file)!=SOURCE_SHA:raise ValueError('MATH source mismatch')
    source = [json.loads(l) for l in source_file.read_text().splitlines()]
    existing = read(assets/'math500.json')
    prior = set(read(old/'cohort/gold.json')) | set(read(prev/'inputs/gold.json'))
    excluded = existing+[r for r in source if r['unique_id'] in prior]
    if len(excluded)!=1172:raise ValueError('Prior cohorts differ')
    chosen, panels, left = cohort(source,excluded,panel_count=40,selection_seed=20261600)
    questions,maximum = render_questions(chosen,existing,read(old/'background-prompts.json'),assets)
    indexed = {q['id']:q for q in questions}
    panel_ids = dict(zip(BOUNDARY+BURST,panels[:8]))
    for index,seed in enumerate(ROUTING):
        whole=[]
        for i in range(8):
            mini=list(panels[8+4*i+index])
            random.Random(f'{seed}:{i}:prefix').shuffle(mini)
            whole.extend(mini)
        panel_ids[seed]=whole
    if len({q for group in panel_ids.values() for q in group}) != 1920:raise ValueError('Question pools overlap')
    inputs=root/'inputs';inputs.mkdir();(inputs/'traces').mkdir();(inputs/'cluster').mkdir()
    repo=Path(study['repo'])
    shutil.copytree(old/'source',inputs/'source',copy_function=shutil.copyfile,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copyfile(repo/'tcr_pipeline_full/tcr_pipeline/matched_real_answers.py',inputs/'source/matched_real_answers.py')
    for name in (*SOURCE_MODULES,'prepare_capacity_followup','prepare_cap_ablation'):
        shutil.copyfile(repo/'cluster'/(name+'.py'),inputs/'cluster'/(name+'.py'))
    cal=read(prev/'inputs/calibration.json')
    prompts=read(old/'background-prompts.json'); lengths=read(old/'lengths.json')
    write(inputs/'questions.json',questions);write(inputs/'gold.json',{r['id']:r['answer'] for r in chosen})
    write(inputs/'calibration.json',cal);write(inputs/'policies.json',[dict(kind='mixture',name='2048',shares={'1:0':1.})])
    shutil.copyfile(out/'design.md',inputs/'design.md')
    blocks=[]
    for turn in range(3):
        for i,seed in enumerate(BOUNDARY):
            pos=(i+turn)%3
            factors=(1,2) if (i+pos)%2==0 else (2,1)
            blocks.append(dict(seed=seed,load=list(RATES)[pos],order=[[f,2048] for f in factors]))
    for seed in BOUNDARY+BURST+ROUTING:
        panel=panel_ids[seed][:48]
        example=build_traces(seed,panel,[indexed[q] for q in panel],prompts,lengths,cal,ALL_RATES)
        for label,trace in example.items():
            write(inputs/'traces'/f'{seed}-{label}.json',trace)
    old_stats=read(Path(read(prev/'study.json')['curated_output'])/'result.json')['conditions']
    hist=[c for c in old_stats if c['cache']==2 and c['budget']==2048]
    predicted=sum(c['target_tokens'] for c in hist)/sum(c['targets'] for c in hist)
    server=read(prev/'inputs/protocol.json')['server_command']+['--enable-per-request-metrics']
    prior_azure=read(Path(study['azure_parent'])/'input-bundle/arrivals.json')
    source_azure=Path(study['azure_parent'])/'downloads/azure-conversation.csv'
    if sha(source_azure)!=prior_azure['source']['sha256']:raise ValueError('Archived Azure source differs')
    ranges=sorted((b['first_data_row_zero_based'],b['first_data_row_zero_based']+b['measurement_arrivals']) for b in prior_azure['blocks'].values())
    shutil.copyfile(source_azure,inputs/'azure.csv')
    protocol=dict(loads=RATES,all_rates=ALL_RATES,blocks=blocks,deadline_s=cal['latency_targets_s'][-1],
                  serving_seeds=BOUNDARY,burst_seeds=BURST,routing_seeds=ROUTING,server_command=server,
                  cache_tokens=[55664,111328],predicted_target_tokens=predicted,azure_reserved_inclusive=ranges,
                  azure_source=prior_azure['source'],bootstrap_draws=10000,bootstrap_seed=20261677)
    write(inputs/'protocol.json',protocol)
    write(inputs/'provenance.json',dict(frozen_utc=datetime.now(timezone.utc).isoformat(),selection_seed=20261600,
          prior_ids=sorted(prior),prior_math500_sha256=sha(assets/'math500.json'),source=read(parent/'downloads/prm-source.json'),
          eligible=left,level_counts=dict(Counter(q['level'] for q in questions)),max_prompt_tokens=maximum,
          questions_by_seed=panel_ids,prior_cache_inputs_sha256=sha(prev/'inputs/SHA256.json')))
    write(inputs/'SHA256.json',{str(f.relative_to(inputs)):sha(f) for f in sorted(inputs.rglob('*')) if f.is_file()})
    verify_bundle(inputs)
    for name in ('SHA256.json','protocol.json','provenance.json'):shutil.copyfile(inputs/name,out/name)
    for f in inputs.rglob('*'):
        if f.is_file():f.chmod(0o444)
    print(f'Froze {len(questions)} unique candidate questions from {left} eligible, {len(blocks)} boundary pairs and 48 master traces.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('study',type=Path)
    freeze(read(parser.parse_args().study))
