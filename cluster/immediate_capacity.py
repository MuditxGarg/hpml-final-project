"""Prepare the matched immediate-admission capacity experiment and its execution shards."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import sys

from cache_budget_sweep import build_traces
from capacity_workloads import routing_traces
from controller_study import read, sha, verify_bundle, write


RATES = ('r700', 'r725', 'r750')
PEAK = dict(zip(RATES, (7.0, 7.25, 7.5)))
RECOVERY = dict(zip(RATES, (2.42, 2.51, 2.60)))


def counts_for_panel(panel):
    # Balance which cycle receives the additional half-request at 7.25.
    high = (362,363) if panel % 2 == 0 else (363,362)
    low = (125,126) if panel < 2 else (126,125)
    return {'r700':(350,121,350,121), 'r725':(high[0],low[0],high[1],low[1]),
            'r750':(375,130,375,130)}


def panel_blocks(seeds):
    orders = {10:((0,1,2),(1,2,0),(2,0,1),(2,1,0)),
              20:((2,0,1),(0,1,2),(1,2,0),(0,2,1))}
    blocks = []
    for panel,seed in enumerate(seeds):
        for turn in range(3):
            for share in ((10,20) if panel % 2 == 0 else (20,10)):
                load = RATES[orders[share][panel][turn]]
                blocks.append(dict(tag=f'{seed}-{load}-s{share}',seed=seed,load=load,share=share,order=['immediate']))
    return blocks


def freeze(study):
    root, repo, previous, output = (Path(study[k]) for k in ('root','repo','previous','curated_output'))
    parent = previous/'inputs'
    verify_bundle(parent)
    previous_study = read(previous/'study.json')
    previous_output = Path(previous_study['curated_output'])
    prior_verification = read(previous_output/'verification.json')
    if prior_verification['status']!='verified' or prior_verification['results_sha256']!=sha(previous_output/'result.json'):
        raise ValueError('The previous reference is missing its verified results')
    ancestor = read(Path(previous_study['previous'])/'study.json')
    bundle = Path(ancestor['queue_parent'])/'input-bundle'
    verify_bundle(bundle)
    sys.path.insert(0,str(parent/'source'))
    p = read(parent/'protocol.json')
    seeds = p['seeds']
    if len(set(seeds)) != 4:
        raise ValueError('Expected four registered panels')
    inp = root/'inputs'
    inp.mkdir()
    (inp/'traces').mkdir()
    for part in ('cluster','source'):
        shutil.copytree(parent/part,inp/part,copy_function=shutil.copyfile,
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ('immediate_capacity','cache_budget_sweep'):
        shutil.copyfile(repo/'cluster'/f'{name}.py',inp/'cluster'/f'{name}.py')
    for name in ('questions.json','gold.json','calibration.json'):
        shutil.copyfile(parent/name,inp/name)
    shutil.copyfile(output/'design.md',inp/'design.md')
    questions = {q['id']:q for q in read(parent/'questions.json')}
    pools = read(parent/'provenance.json')['questions_by_seed']
    prompts, lengths = read(bundle/'background-prompts.json'),read(bundle/'lengths.json')
    cal = read(parent/'calibration.json')
    anchors, counts, trace_stats = {},{},{}
    for panel,seed in enumerate(seeds):
        pool = pools[str(seed)]
        counts[seed] = counts_for_panel(panel)
        masters = build_traces(seed,pool[:48],[questions[i] for i in pool[:48]],prompts,lengths,cal,counts[seed])
        for load,master in masters.items():
            observed = [sum(e['stream']=='background' and e['phase']==f'interval-{i}' for e in master['events'])
                        for i in range(1,5)]
            if observed!=list(counts[seed][load]):
                raise ValueError('Master background count differs from the registered schedule')
            for share,trace in routing_traces(master,pool,p['target_cost']).items():
                tag = f'{seed}-{load}-s{share}'
                path = inp/'traces'/(tag+'.json')
                write(path,trace)
                if load=='r750':
                    anchors[tag] = sha(parent/'traces'/path.name)
                    if sha(path)!=anchors[tag]:
                        raise ValueError(f'Rebuilt reference differs from previous offers: {tag}')
                trace_stats[tag] = dict(targets=trace['target_count'],background=sum(
                    e['stream']=='background' and e['measured'] for e in trace['events']),
                    master_counts=observed,planned_quarters=trace['planned_quarters'])
    protocol = dict(p, loads={s:dict(reference_peak_rps=PEAK[s],reference_recovery_rps=RECOVERY[s]) for s in RATES},
                    policies={'immediate':None},blocks=panel_blocks(seeds),quarter_background_counts=counts)
    write(inp/'protocol.json',protocol)
    write(inp/'provenance.json',dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
        previous_inputs_sha256=sha(parent/'SHA256.json'),previous_result_sha256=prior_verification['results_sha256'],
        previous_quarters_sha256=sha(previous_output/'quarters.csv'),previous_raw_sources_sha256=sha(previous_output/'raw-sources.json'),
        previous_verification_sha256=sha(previous_output/'verification.json'),previous_pool_sha256=sha(parent/'provenance.json'),
        repeated_trace_sha256=anchors,trace_stats=trace_stats))
    write(inp/'SHA256.json',{str(f.relative_to(inp)):sha(f) for f in sorted(inp.rglob('*')) if f.is_file()})
    verify_bundle(inp)
    for f in inp.rglob('*'):
        if f.is_file():
            f.chmod(0o444)
    for name in ('protocol.json','provenance.json','SHA256.json'):
        shutil.copyfile(inp/name,output/name)
    master = read(inp/'SHA256.json')
    lanes = {}
    for name, assigned in [('a',[seeds[0],seeds[3]]),('b',[seeds[1],seeds[2]])]:
        lane = root/('lane-'+name)
        lane.mkdir()
        local = lane/'inputs'
        shutil.copytree(inp,local,copy_function=os.link,ignore=lambda d,n: {'protocol.json','SHA256.json'} if Path(d)==inp else set())
        blocks = [b for b in protocol['blocks'] if b['seed'] in assigned]
        write(local/'protocol.json',dict(protocol,blocks=blocks))
        write(local/'SHA256.json',dict(master,**{'protocol.json':sha(local/'protocol.json')}))
        for f in ['protocol.json','SHA256.json']:
            (local/f).chmod(0o444)
        verify_bundle(local)
        write(lane/'study.json',dict(study,root=str(lane)))
        lanes[name]=dict(seeds=assigned,blocks=[b['tag'] for b in blocks],manifest_sha256=sha(local/'SHA256.json'))
    execution = dict(inputs_sha256=sha(inp/'SHA256.json'),lanes=lanes)
    write(root/'lanes.json',execution)
    write(output/'execution.json',execution)
    print(f'Froze {len(trace_stats)} cells and verified {len(anchors)} byte-identical reference traces.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    freeze(read(parser.parse_args().study))
