"""Qualify a pressure waveform from background-only requests and measured vLLM waiting gauges."""
import argparse
import json
from pathlib import Path
import shutil
import sys

from controller_study import read, sha, write

WAITING = 'vllm:num_requests_waiting'


def queue_evidence(samples, phases, key='metrics'):
    valid = [(s['at_s'],s[key][WAITING]) for s in samples if WAITING in s.get(key,{})]
    result = []
    for i, phase in enumerate(p for p in phases if p['phase']!='warmup'):
        start, end = phase['start_s'], phase['end_s']
        seen = [(t,w) for t,w in valid if start<=t<end]
        previous = first = None
        longest = 0.
        for t,w in seen:
            if w<=0:
                first=None
            else:
                if first is None or t-previous>2.5:first=t
                longest=max(longest,t-first)
            previous=t
        n=len(seen)
        fraction=sum(w>0 for t,w in seen)/n if n else None
        coverage=n>=.85*(end-start)
        result.append(dict(phase=phase['phase'],pressure=i%2==0,samples=n,coverage=coverage,
                          waiting_fraction=fraction,longest_wait_s=longest,max_waiting=max((w for t,w in seen),default=None),
                          mean_waiting=sum(w for t,w in seen)/n if n else None,
                          last_ten_zero=any(w==0 for t,w in seen if t>=end-10),
                          sustained=coverage and fraction is not None and fraction>=.5 and longest>=12))
    return result


def qualifies(stages, background):
    return (bool(background) and all(p['coverage'] for p in stages)
            and any(p['sustained'] for p in stages if p['pressure']) and stages[-1]['last_ten_zero']
            and sum(j['status']=='completed' for j in background)/len(background)>=.99
            and not any(j['status']=='drop' for j in background))


def active_workloads(bundle, protocol, calibration, destination):
    target_fraction=protocol['target_fraction']
    if 'target_reference_ceiling' not in protocol:
        return bundle,target_fraction
    from prepare_queued_midpoint import arrival_block
    scale=max(1.,calibration['contended_rate_rps']/protocol['target_reference_ceiling'])
    layout_dir=destination/'layouts'
    layout_dir.mkdir(exist_ok=False)
    panels=read(bundle/'cohort/plan.json')['panels']
    hashes={}
    for candidate in protocol['pressure_qualification']['candidates']:
        filename=candidate['layout']
        path=layout_dir/filename
        if scale==1.:
            shutil.copyfile(bundle/filename,path)
        else:
            layout=read(bundle/filename)
            for seed,block in layout['blocks'].items():
                panel=block['panel']
                regenerated=arrival_block(int(seed),panels[max(0,panel-1)],round(candidate['high_multiplier']*100),
                                          block['order'],panel,background_scale=scale)
                old=[(t,q) for t,q in block['arrivals'] if q is not None]
                new=[(t,q) for t,q in regenerated['arrivals'] if q is not None]
                if old!=new:raise ValueError('Scaling changed a target arrival or identity')
                layout['blocks'][seed]=regenerated
            layout['source']['background_count_scale']=scale
            write(path,layout)
        hashes[filename]=sha(path)
    write(destination/'active-layouts.json',dict(background_count_scale=scale,active_target_fraction=target_fraction/scale,
          calibrated_rate_rps=calibration['contended_rate_rps'],sha256=hashes))
    return layout_dir,target_fraction/scale


def run(bundle, calibration_path, out, url):
    sys.path.insert(0,str(bundle/'source'))
    from matched_real_answers import build_parser, context
    from matched_serving import run_cell, wait_idle
    from recorded_arrivals import recorded_block
    from sustained_calibration import write_rows
    out.mkdir(parents=True,exist_ok=False)
    protocol=read(bundle/'protocol.json')
    layout_dir,target_fraction=active_workloads(bundle,protocol,read(calibration_path),out)
    rule=protocol['pressure_qualification']
    attempts=[]
    result=dict(status='running',chosen=None,attempts=attempts,active_target_fraction=target_fraction)
    for candidate in rule['candidates']:
        filename=candidate['layout']
        parser,_=build_parser()
        args=parser.parse_args(['run','--plan',str(bundle/'cohort/plan.json'),'--lengths',str(bundle/'lengths.json'),
             '--prompts',str(bundle/'prompts.json'),'--calibration',str(calibration_path),'--policies',str(bundle/'policies.json'),
             '--actions',*protocol['actions'],'--hardware-json',str(calibration_path),'--out',str(out),
             '--recorded-arrivals',str(layout_dir/filename),'--warmup',str(protocol['warmup_s']),
             '--target-fraction',str(target_fraction),'--url',url])
        ctx=context(args)
        pilots=[]
        attempts.append(dict(**candidate,pilots=pilots))
        for seed in rule['seeds']:
            trace,_=recorded_block(ctx,seed,args.warmup)
            wait_idle(url)
            telemetry=[]
            rows=run_cell(trace,url,'m',0,0,ctx['budget'],timeout_s=120,drain_s=120,max_inflight=512,
                          telemetry=telemetry,metrics_interval_s=1)
            wait_idle(url)
            tag=filename.removesuffix('.json')+'-'+str(seed)
            write_rows(out/(tag+'-metrics.jsonl'),telemetry)
            write_rows(out/(tag+'-jobs.jsonl'),rows)
            write(out/(tag+'-trace.json'),trace)
            phases=queue_evidence(telemetry,trace['schedule'],'gauges')
            bg=[r for r in rows if r['stream']=='background' and r['measured']]
            passed=qualifies(phases,bg)
            pilots.append(dict(seed=seed,background_offers=len(bg),completed=sum(r['status']=='completed' for r in bg),
                               phases=phases,passed=passed,trace_sha256=sha(out/(tag+'-trace.json'))))
            write(out/'qualification.json',result)
            print(filename,seed,'passed',passed,'pressure fractions',[round(p['waiting_fraction'] or 0,2) for p in phases if p['pressure']],flush=True)
            if not passed:break
        if len(pilots)==len(rule['seeds']) and all(p['passed'] for p in pilots):
            result.update(status='qualified',chosen=filename,layout_sha256=sha(layout_dir/filename),high_multiplier=candidate['high_multiplier'])
            break
    if result['chosen'] is None:result['status']='unqualified'
    write(out/'qualification.json',result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('bundle','calibration','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--url',required=True)
    a=p.parse_args()
    run(a.bundle,a.calibration,a.out,a.url)
