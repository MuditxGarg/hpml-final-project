"""Choose the registered boundary and run the paired burst and controller stages."""
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import sys

from controller_study import read, sha, verify_bundle, write
from mixed_cache_probe import measure
from pressure_followup import server
from run_dynamic_load import gpu_hardware


def select_rate(study):
    from controller_report import phase_background
    from report_cap_ablation import json_rows

    root=Path(study['root']);inp=root/'inputs'
    p=read(inp/'protocol.json')
    scores={}
    seal=sha(inp/'SHA256.json')
    for record in p['blocks']:
        tag=f"{record['seed']}-{record['load']}"
        trace_path=inp/'traces'/(tag+'.json')
        trace=read(trace_path)
        base=root/'blocks'/tag
        done=read(base/'done.json')
        if done['trace_sha256']!=sha(trace_path) or done['inputs_sha256']!=seal or done['order']!=record['order']:
            raise ValueError('Boundary receipt differs from its registered block')
        for factor,budget in record['order']:
            jobs=json_rows(base/('job-'+done['job'])/f'x{factor}-{budget}'/'jobs.jsonl')
            if len(jobs)!=len(trace['events']) or any(any(r.get(k)!=v for k,v in ev.items()) for r,ev in zip(jobs,trace['events'])):
                raise ValueError('Boundary raw offers differ from the rate plan')
            vals=scores.setdefault(record['load'],{}).setdefault(str(factor),[])
            for i in range(4):
                cohort=[j for j in jobs if j['phase']==f'interval-{i+1}' and j['stream']=='background']
                if len(cohort)!=p['loads'][record['load']][i%2]:raise ValueError('Wrong boundary interval size')
                vals.append(phase_background(cohort,p['deadline_s'])['meets_loose'])
    if any(len(scores[rate][str(f)])!=16 for rate in p['loads'] for f in [1,2]):
        raise ValueError('The capacity decision requires four matched panels per rate')
    passes={r:{f:sum(v) for f,v in scores[r].items()} for r in p['loads']}
    chosen=next((r for r in p['loads'] if passes[r]['2']<16),'r798')
    return dict(rate=chosen,passes=passes,checks_per_cache_per_rate=16,inputs_sha256=seal)


def freeze(study):
    from capacity_workloads import freeze_options
    root=Path(study['root']);out=Path(study['curated_output'])
    extension=root/'extension';extension.mkdir()
    for name in ['capacity_workloads.py','capacity_extensions.py']:
        shutil.copyfile(Path(study['repo'])/'cluster'/name,extension/name)
    freeze_options(study,extension)
    write(extension/'SHA256.json',{str(f.relative_to(extension)):sha(f) for f in sorted(extension.rglob('*')) if f.is_file()})
    verify_bundle(extension)
    for f in extension.rglob('*'):
        if f.is_file():f.chmod(0o444)
    shutil.copyfile(extension/'SHA256.json',out/'followup-SHA256.json')
    shutil.copyfile(extension/'catalog.json',out/'followup-protocol.json')
    print('Frozen burst and routing inputs for all four possible rate decisions.')


def policy_for(name,trace):
    from load_policy import Mixture, Quota
    if name=='2048':
        return Mixture(dict(name='2048',shares={'1:0':1.}))
    modes={'queue-midpoint':'queue','blind-midpoint':'blind'}
    n=trace['target_count']
    if n%3:raise ValueError('Routed target count must be divisible by three')
    return Quota(dict(name=name,mode=modes[name],limited_count=n//3,standard='1:0',
                      limited='1:0+cap@1536',max_signal_age_s=5))


def run(stage,study):
    root=Path(study['root']);assets=Path(study['assets']);inp=root/'inputs';ext=root/'extension'
    verify_bundle(inp);verify_bundle(ext)
    selection=select_rate(study)
    stage_root=root/stage;stage_root.mkdir(exist_ok=True)
    if stage=='routing':
        expect=read(root/'bursts/selection.json')
        burst_dir=root/'bursts/blocks'
        if expect!=selection or sum(1 for _ in burst_dir.glob('*/done.json'))!=4:
            raise ValueError('The matched burst stage must finish first')
    if (stage_root/'selection.json').exists() and read(stage_root/'selection.json')!=selection:
        raise ValueError('Selected rate changed on restart')
    write(stage_root/'selection.json',selection)
    rate=selection['rate'];catalog=read(ext/'catalog.json')[rate][stage]
    sys.path.insert(0,str(inp/'source'))
    os.environ.update(HF_HOME=str(assets/'hf-cache'),HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',
            TOKENIZERS_PARALLELISM='false',VLLM_NO_USAGE_STATS='1',DO_NOT_TRACK='1',
            VLLM_USE_FLASHINFER_SAMPLER='0',PYTHONDONTWRITEBYTECODE='1')
    os.environ['PATH']=str(assets/'gpu-env/bin')+os.pathsep+os.environ.get('PATH','')
    import torch
    from matched_real_answers import load_tokenizer
    if torch.cuda.device_count()!=1:raise ValueError('Expected exactly one allocated L40S')
    hw=gpu_hardware(torch.cuda.get_device_properties(0))
    if 'L40S' not in hw['gpu']:raise ValueError('Wrong GPU family')
    os.environ['LATTE_GPU_UUID']=hw['uuid']
    job=os.environ['SLURM_JOB_ID'];session=stage_root/('job-'+job);session.mkdir()
    write(session/'hardware.json',hw)
    qs=read(inp/'questions.json');cal=read(inp/'calibration.json');protocol=read(inp/'protocol.json')
    tokenizer=load_tokenizer()
    blocks=stage_root/'blocks';blocks.mkdir(exist_ok=True)
    seal=sha(ext/'SHA256.json')
    state=dict(status='running',job=job,uuid=hw['uuid'],completed=[],rate=rate)
    write(session/'state.json',state)
    with (stage_root/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            for entry in catalog:
                base=blocks/entry['tag'];base.mkdir(exist_ok=True)
                done=base/'done.json'
                if done.exists():
                    previous=read(done)
                    if previous['extension_sha256']!=seal or previous['entry']!=entry or previous['rate']!=rate:
                        raise ValueError('Existing completed quartet or triplet differs from assigned conditions')
                    continue
                attempt=base/('job-'+job);attempt.mkdir()
                for cell in entry['cells']:
                    trace=read(ext/'options'/rate/cell['trace'])
                    name=cell['name'];state.update(block=entry['tag'],cell=name)
                    write(session/'state.json',state)
                    with server(protocol['server_command'],cell['cache'],attempt/(name+'-server')) as url:
                        measure(url,trace,qs,tokenizer,policy_for(cell['policy'],trace),cal,attempt/name)
                    print('Completed',entry['tag'],name,flush=True)
                write(done,dict(entry=entry,rate=rate,job=job,uuid=hw['uuid'],extension_sha256=seal,
                                inputs_sha256=selection['inputs_sha256']))
                state['completed'].append(entry['tag'])
            state.update(status='complete',cell=None,block=None)
        except BaseException as exc:
            state.update(status='failed',error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            write(session/'state.json',state)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['freeze','bursts','routing'])
    parser.add_argument('study',type=Path)
    args=parser.parse_args();s=read(args.study)
    if args.stage=='freeze':freeze(s)
    else:run(args.stage,s)
