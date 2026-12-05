"""Cross-check published denominators, grade transitions, deadlines and server requests against raw records."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import subprocess
import time

p=Path(__file__).resolve().parent
read=lambda f:json.loads(f.read_text())
sys.path.insert(0,str(p/'inputs/source'))
from answer_scoring import last_boxed,is_correct
s=read(p/'study.json'); preview=len(sys.argv)>1
out=Path(sys.argv[1]) if preview else Path(s['curated_output'])
protocol=read(p/'inputs/protocol.json'); provenance=read(p/'inputs/provenance.json')
gold=read(p/'inputs/gold.json');limit=protocol['deadline_s']
result=read(out/'result.json')
def csvrows(name):
    with (out/name).open() as fp:return list(csv.DictReader(fp))
published={(int(r['seed']),r['load'],int(r['cache']),int(r['budget'])):r for r in csvrows('cells.csv')}
actual={}
quarter_ok=0
quarter_late=0
status=Counter()
worst_lag=0.
incomplete_cells=[]
for block in protocol['blocks']:
    seed,load=block['seed'],block['load']
    if preview and (seed,load,*block['order'][0]) not in published:continue
    root=p/'blocks'/f'{seed}-{load}'
    done=read(root/'done.json')
    trace=read(p/'inputs/traces'/f'{seed}-{load}.json')
    expects={ev['id']:ev for ev in trace['events']}
    for cache,budget in block['order']:
        k=(seed,load,cache,budget);cell=published[k]
        d=root/('job-'+done['job'])/f'x{cache}-{budget}'
        rows=[json.loads(line) for line in (d/'jobs.jsonl').read_text().splitlines()]
        assert len(rows)==len(expects)
        assert {v['id'] for v in rows}==set(expects)
        for e in rows:
            assert all(e[n]==w for n,w in expects[e['id']].items())
        targets={};phases=defaultdict(list)
        for row in rows:
            if not row['measured']:continue
            outcome=row['status']
            status[(row['stream'],outcome)]+=1
            worst_lag=max(worst_lag,row.get('dispatch_lag_s') or 0)
            if row['stream']=='background':
                phases[row['phase']].append(row['latency_s'] if outcome=='completed' else math.inf)
                continue
            q=row['question_id']
            if outcome in ('completed','no_answer'):
                part,=row['parts'];stage,=part['stages'];request=stage['request'];response=stage['response'];choice,=response['choices']
                seed_expected=int(hashlib.sha256(f'{seed}:{q}:0'.encode()).hexdigest()[:8],16)%(2**31)
                assert request['max_tokens']==budget and request['seed']==seed_expected and request['stream'] is False
                assert request['top_p']==.95 and request['temperature']==.6 and request['top_k']==20 and request['ignore_eos'] is False
                assert response['usage']['completion_tokens']==row['completion_tokens']
                answer=last_boxed(choice['text'])
                correct=bool(answer is not None and is_correct(gold[q],answer))
                tx=hashlib.sha256(choice['text'].encode()).hexdigest()
                tag=choice['finish_reason']
                item=(correct,correct and row['latency_s']<=limit,tx,tag,outcome)
            else:item=(False,False,None,None,outcome)
            targets[q]=item
        assert len(targets)==48 and set(targets)==set(provenance['questions_by_seed'][str(seed)])
        c=sum(r[0] for r in targets.values()); t=sum(r[1] for r in targets.values()); bg=sum(x<=limit for vals in phases.values() for x in vals)
        q95=[sorted(v)[math.ceil(.95*len(v))-1] for v in phases.values()]
        passes=sum(y<=limit for y in q95)
        quarter_ok+=passes;quarter_late+=4-passes
        assert (c,t,bg,passes)==tuple(int(cell[f]) for f in ('correct','timely','timely_background','passed_quarters'))
        assert all(len(phases[f'interval-{i+1}'])==protocol['loads'][load][i%2] for i in range(4))
        server=[json.loads(l) for l in (d/'server.jsonl').open()]
        counters=[r for r in server if 'vllm:generation_tokens_total' in r.get('metrics',{})]
        wall=counters[-1]['at_s']-counters[0]['at_s']
        assert math.isclose((bg+t)/wall,float(cell['whole_server_goodput']))
        if cell['power_coverage_error']:incomplete_cells.append(k)
        actual[k]=targets
        assert sum((r.get('completion_tokens') or 0) for r in rows if r['measured'] and r['stream']=='target')==int(cell['target_tokens'])
swaps=[]
for load in protocol['loads']:
    left_right=[(2,b,1,b) for b in (1536,2048)]+[(c,1536,c,2048) for c in (1,2)]
    for c1,b1,c0,b0 in left_right:
        tally=Counter()
        for seed in provenance['serving_seeds']:
            if preview and (seed,load,c1,b1) not in actual:continue
            left,right=actual[(seed,load,c1,b1)],actual[(seed,load,c0,b0)]
            for q in left:
                x,y=left[q],right[q]
                tally['offers']+=1
                tally['eventual_correct_gain']+=int(x[0] and not y[0]);tally['eventual_correct_loss']+=int(y[0] and not x[0])
                tally['timely_correct_gain']+=int(x[1] and not y[1]);tally['timely_correct_loss']+=int(y[1] and not x[1])
                tally['identical_output_text']+=int(x[2] is not None and x[2]==y[2])
                tally['both_correct_left_only_timely']+=int(x[0] and y[0] and x[1] and not y[1])
                tally['both_correct_right_only_timely']+=int(x[0] and y[0] and y[1] and not x[1])
                tally['left_length_stop']+=int(x[3]=='length');tally['right_length_stop']+=int(y[3]=='length')
        if not tally:continue
        swaps.append(dict(load=load,left_cache=c1,left_budget=b1,right_cache=c0,right_budget=b0,**tally))
assert sum(v['offers'] for v in swaps)==result['target_offers'] and len(published)==len(actual)==result['completed_cells']
assert quarter_ok+quarter_late==result['quarter_checks']
if not preview:assert (len(actual),result['target_offers'],result['background_offers'])==(48,2304,38720)
assert sum(v for (stream,_),v in status.items() if stream=='target')==result['target_offers']
assert sum(v for (stream,_),v in status.items() if stream=='background')==result['background_offers']
digest=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
report=dict(checked_epoch=time.time(),raw_cell_grades_checked=len(actual),deadline_checks=quarter_ok+quarter_late,
            bg_quarters_passing=quarter_ok,bg_quarters_missed=quarter_late,raw_target_offers=result['target_offers'],raw_bg_offers=result['background_offers'],
            statuses={stream:{name:n for (s,name),n in status.items() if s==stream} for stream in ('target','background')},
            max_dispatch_lag_s=worst_lag,cells_lacking_complete_power=incomplete_cells,output_fingerprints=digest(out/'measured-sources.json'),
            independent_checker_sha256=digest(Path(__file__)),paired_target_transitions=swaps)
if not preview:
    jobs=read(out/'jobs.json')
    account=read(out/'accounting.json')
    job_ids=set(account['jobs'])|{jobs['report']}
    table=subprocess.check_output(['sacct','-X','-P','-j',','.join(sorted(job_ids)),'-o',
                                   'JobID,State%30,ExitCode,Start,End,ElapsedRaw,AllocTRES%110,NodeList'],text=True)
    rows={r['JobID']:r for r in csv.DictReader(table.splitlines(),delimiter='|') if r['JobID'] in job_ids}
    assert rows.keys()==job_ids and rows[jobs['report']]['State']=='COMPLETED' and rows[jobs['report']]['ExitCode']=='0:0'
    assert all(r['State'].split()[0] not in ('PENDING','RUNNING','COMPLETING','CONFIGURING') for r in rows.values())
    account.update(jobs=rows,active_study_jobs=0)
    (out/'accounting.json').write_text(json.dumps(account,indent=2)+'\n')
    (out/'slurm-accounting.txt').write_text(table)
    report['all_study_jobs_terminal']=True
(out/'raw-validation.json').write_text(json.dumps(report,indent=2)+'\n')
print(f"Independently reproduced {len(actual)} cells, {result['target_offers']} target offers, {result['background_offers']} background offers and {result['quarter_checks']} failure-aware p95s.")
