"""Verify the published burst comparison independently from saved raw requests and write its interpretation."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys


def read(path):
    return json.loads(path.read_text())


def rows(path):
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rt',newline='') as src:
        yield from csv.DictReader(src)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(study):
    root,dest=Path(study['root']),Path(study['output'])
    sys.path.insert(0,str(root/'inputs/source'))
    from answer_scoring import is_correct, last_boxed
    spec=read(root/'protocol.json')
    final=read(dest/'decision.json')
    assert final['protocol_sha256']==digest(root/'protocol.json')
    for name in ('decision.json','cells.csv','intervals.csv','grades.csv.gz','timings.csv.gz','verification.json','README.md'):
        assert digest(dest/name)==digest(root/'verified-results'/name)
    def index(file,field):
        result={}
        for r in rows(dest/file):
            key=r['group'],r['arm'],r[field]
            assert key not in result
            result[key]=r
        return result
    timings=index('timings.csv.gz','event')
    grades=index('grades.csv.gz','event')
    checks=index('intervals.csv','phase')
    n,answers,cohorts=len(timings),len(grades),len(checks)
    starts=0
    missed=[]
    for cell in rows(dest/'cells.csv'):
        name,arm,job=cell['group'],cell['arm'],cell['job']
        trace_name='background.json' if arm=='background' else 'mixed.json'
        window=root/'inputs'/cell['window']
        trace,gold=read(window/trace_name),read(window/'gold.json')
        attempt=root/'runs'/name/('job-'+job)/(cell['position']+'-'+arm)
        raw=attempt/'jobs.jsonl'
        receipt=read(dest/'verification.json')[cell['stage']]['raw_sha256']
        assert receipt[str(raw.relative_to(root))]==digest(raw)
        phases=defaultdict(list);delivered=0
        with raw.open() as src:
            for idx,(e,line) in enumerate(zip(trace['events'],src,strict=True)):
                r=json.loads(line)
                assert all(r.get(k)==v for k,v in e.items())
                if not e['measured']:
                    continue
                key=name,arm,e['id']
                t=timings.pop(key)
                complete=r['status'] in ('completed','no_answer')
                latency=r['finished_at_s']-e['at_s'] if complete else math.inf
                assert float(t['offered_at_s'])==e['at_s'] and t['status']==r['status']
                if complete:
                    assert r['replica']==idx%int(cell['replicas'])
                    assert abs(float(t['latency_s'])-latency)<1e-7
                if e['stream']=='target':
                    g=grades.pop(key)
                    if complete:
                        step,=[s for p in r['parts'] for s in p['stages']]
                        assert step['request']['max_tokens']==(1536 if arm=='mixed1536' else 2048)
                        seed=int(hashlib.sha256(f"{trace['seed']}:{e['question_id']}:0".encode()).hexdigest()[:8],16)%(2**31)
                        assert step['request']['seed']==seed
                        answer=last_boxed(step['response']['choices'][0]['text'])
                    else:
                        answer=None
                    correct=bool(r['status']=='completed' and answer is not None and is_correct(gold[e['question_id']],answer))
                    useful=correct and latency<=spec['deadline_s']
                    assert (g['correct']=='True')==correct and (g['timely']=='True')==useful
                else:
                    phases[e['phase']].append(latency)
                    useful=r['status']=='completed' and latency<=spec['deadline_s']
                assert (t['useful']=='True')==useful
                delivered+=int(useful)
        assert len(phases)==12 and delivered==int(cell['delivered'])
        elapsed=read(attempt/'clocks.json')['wall_s']
        assert math.isclose(delivered/elapsed,float(cell['goodput']),rel_tol=1e-10)
        assert math.isclose(delivered*3600/(elapsed*int(cell['replicas'])),float(cell['deliveries_per_gpu_hour']),rel_tol=1e-10)
        starts+=int(cell['replicas'])
        for phase,values in phases.items():
            p=sorted(values)[math.ceil(len(values)*.95)-1]
            q=checks.pop((name,arm,phase))
            assert len(values)==int(q['jobs']) and math.isclose(p,float(q['unconditional_p95_s'] or 'inf'),abs_tol=1e-7)
            assert (q['meets_loose']=='True')==(p<=spec['deadline_s'])
            if p>spec['deadline_s']:
                missed.append(dict(group=name,window=cell['window'],arm=arm,phase=phase,p95_s=p if math.isfinite(p) else None))
    assert not timings and not grades and not checks and n==final['measured_offer_count'] and starts==final['audited_starts']
    assert final['attempted_starts']<=20
    result=dict(status='verified',starts=starts,measured_offers=n,regraded_answers=answers,checked_intervals=cohorts,
                published_decision_sha256=digest(dest/'decision.json'),misses=missed)
    (dest/'independent-verification.json').write_text(json.dumps(result,indent=2)+'\n')
    primary,follow=final['stages']
    conditions={c['arm']:c for c in primary['conditions']}
    def stats(c):
        tail='∞' if c['worst_s'] is None else f"{c['worst_s']:.2f}"
        return f"{c['passed']}/{c['intervals']} passing intervals and a worst background p95 of {tail} s"
    if not final['full_followup']:
        recommendation='Complete the remaining matched workloads before making a deployment decision.'
    elif follow['stage']=='capacity':
        dual=next(c for c in follow['conditions'] if c['arm']=='replicas2')
        q=follow['quality'][0]
        if dual['passed']==dual['intervals'] and all(q[k]['ci95'][0]>=-.05 for k in ('timely','correct')):
            recommendation='Validate the two-replica setting on the four reserved arrival windows at the same total demand, then weigh the observed benefit against GPU-hours. The evidence here covers two repeats of one severe burst.'
        else:
            recommendation='Locate the two-replica capacity boundary on this burst with the same original-offer deadline and paired MATH quality checks before trying a broader rollout.'
    elif follow['stage']=='confirmation':
        recommendation=('Use 1,536 as the experimental reference on these arrivals and test an adaptive switch against a quota-matched load-blind comparator.'
                        if 'cleared' in final['verdict'] else 'Keep 2,048 as the serving reference and examine the held-out intervals and question pairs driving the miss before tuning a controller.')
    elif follow['stage']=='deferral':
        a,b=(next(c for c in follow['conditions'] if c['arm']==arm) for arm in ('queue-delay','blind-delay'))
        qual=next(q for q in follow['quality'] if q['candidate']=='queue-delay' and q['reference']=='mixed2048')
        advances=a['passed']==a['intervals'] and a['goodput']>b['goodput'] and all(qual[k]['ci95'][0]>=-.05 for k in ('timely','correct'))
        recommendation=('Validate queue-triggered deferral on untouched arrivals.' if advances else
                        'Keep the simpler immediate-admission reference and use the completed matched controls to choose the next capacity intervention.')
    else:
        recommendation='Use the third matched replay to identify unstable interval decisions. Collect independent arrival windows before claiming a general controller benefit.'
    lines=['# What the burst experiment established','',final['verdict']+' '+final['detail'],'',
           'At 5.00 reference requests/s on the two primary excerpts, mixed traffic at 2,048 tokens produced '+stats(conditions['mixed2048'])+
           '. At 1,536 tokens it produced '+stats(conditions['mixed1536'])+'. Background alone produced '+stats(conditions['background'])+'.',
           '',recommendation,'',f"The independent audit reconstructed {cohorts} interval p95s and regraded {answers:,} MATH offers across {starts} fresh server starts.",
           '', '[Full results and paired quality bounds](README.md) · [Independent audit](independent-verification.json) · [Burst timeline](burst-timeline.md)']
    (dest/'INTERPRETATION.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='misses'}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    args=parser.parse_args()
    verify(read(args.study))
