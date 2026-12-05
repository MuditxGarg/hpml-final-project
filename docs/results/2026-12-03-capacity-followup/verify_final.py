"""Reproduce deadlines, grades, timing components and token shares directly from captured responses."""
import csv
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from statistics import median

root=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_text())
def write(path,v):
    path.write_text(json.dumps(v,indent=2)+'\n')
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
def readlines(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]
def cid(r):
    return (r['stage'],int(r['seed']),r['rate'],r['shape'],int(r['share']),int(r['cache']),r['policy'])
def agrees(rec,key,value):
    got=rec[key]
    if value is None:
        assert got in ('',None),(key,got,value)
    else:
        assert math.isclose(float(got),value,abs_tol=1e-12),(key,got,value)
def arggrade(response,gold):
    from answer_scoring import last_boxed,is_correct
    answer=last_boxed(response['choices'][0]['text'])
    return bool(answer is not None and is_correct(gold,answer))
def checked_input(path):
    for rel, expected in read(path/'SHA256.json').items():
        assert digest(path/rel)==expected,rel

sys.path.insert(0,str(root/'inputs/source'))
study=read(root/'study.json')
preview=len(sys.argv)>1
out=Path(sys.argv[1]) if preview else Path(study['curated_output'])
def table(name):
    with (out/name).open() as fp:
        return list(csv.DictReader(fp))
p=read(root/'inputs/protocol.json')
gold=read(root/'inputs/gold.json')
pv=read(root/'inputs/provenance.json')
res=read(out/'result.json')
checked_input(root/'inputs')
checked_input(root/'extension')
raw_sources=read(out/'raw-sources.json')
assert raw_sources['inputs']==digest(root/'inputs/SHA256.json') and raw_sources['extension']==digest(root/'extension/SHA256.json')
for group in raw_sources['cells'].values():
    for rel,sha in group.items():
        assert sha==digest(root/rel)
for name,sha in read(Path(study['curated_output'])/'analysis-provenance.json')['scripts'].items():
    assert digest(root/'reporting'/name)==sha
cells={cid(c):c for c in table('cells.csv')}
quarters={(cid(q),q['phase']):q for q in table('quarters.csv')}
grades={(cid(g),g['question']):g for g in table('targets.csv')}
with gzip.open(out/'request-timing.csv.gz','rt') as fp:
    timing={(cid(t),t['event']):t for t in csv.DictReader(fp)}
timing_groups=defaultdict(list)
status=Counter()
counts=Counter()
passes=Counter()
target_ids=set()
raw_offers=set()
timed_cells=Counter()
duration=defaultdict(float)
demand=Counter()
timely_counts=Counter()
subset_ids=defaultdict(set)
shapes={}
cache_offers={}
choice_counts=Counter()
all_quarters=0
worst_dispatch=0.
missing_power=[]
keys=['queue_s','scheduled_to_first_s','generation_s','latency_s']
time_fields=['queue_time_ms','time_to_first_token_ms','generation_time_ms']
def valid_ms(metrics, field):
    value=metrics.get(field)
    return (value/1000.0 if isinstance(value,(float,int)) and math.isfinite(value) and value>=0 else None)
for key,cell in cells.items():
    stage,seed,rate,shape,share,factor,policy=key
    cond=key[:1]+key[2:]
    if stage=='boundary':
        block=root/'blocks'/f'{seed}-{rate}'; name=f'x{factor}-2048'
        trace=root/'inputs/traces'/f'{seed}-{rate}.json'
    elif stage=='bursts':
        block=root/'bursts/blocks'/str(seed); name=f'{shape}-x{factor}'
        trace=root/'extension/options'/rate/f'{seed}-{shape}.json'
    else:
        block=root/'routing/blocks'/f'{seed}-s{share}';name=policy
        trace=root/'extension/options'/rate/f'{seed}-s{share}.json'
    tr=read(trace);events=tr['events']
    receipt=read(block/'done.json');assert cell['job']==receipt['job'] and cell['uuid']==receipt['uuid']
    folder=block/('job-'+receipt['job'])/name
    raw=readlines(folder/'jobs.jsonl')
    assert len(raw)==len(events)==len(set(e['id'] for e in raw))
    assert all(all(r.get(field)==v for field,v in e.items()) for r,e in zip(raw,events))
    observed=[e for e in raw if e['measured']]
    identity=tuple((r['id'],r.get('question_id'),r.get('prompt'),str(r.get('lengths'))) for r in observed)
    same=(stage,seed,rate,share)
    if same in cache_offers:assert cache_offers[same]==identity
    else:cache_offers[same]=identity
    if stage=='bursts':shapes[(seed,shape)]=(tr['azure_window'],[e['at_s'] for e in observed])
    target=[e for e in observed if e['stream']=='target']
    ids={r['question_id'] for r in target}
    assert len(ids)==len(target) and len(ids)>0
    assert ids<=set(pv['questions_by_seed'][str(seed)])
    if stage!='routing':assert len(ids)==48
    else:subset_ids[(seed,share)]=ids
    target_ids.update(ids)
    phase_lat=defaultdict(list)
    capped=0;tc=0;correct=0;bg_good=0
    perstream_tokens=Counter()
    ordered=sorted(target,key=lambda r:r.get('policy_decision_index',-1)) if policy!='2048' else target
    blind=set(sorted(ids,key=lambda q:sha256(f'{policy}:{seed}:{q}'.encode()).digest())[:len(ids)//3])
    expected_budget={}
    for i,t in enumerate(ordered):
        if policy=='2048':
            short=False
        elif policy=='blind-midpoint':
            assert t['policy_decision_index']==i
            short=t['question_id'] in blind
        else:
            assert t['policy_decision_index']==i
            signal=t['policy_signal']
            wanted=not signal or signal['age_s']>5 or signal['waiting']>0
            left_quota=len(ids)//3-capped
            short=left_quota>0 and (wanted or left_quota==len(ordered)-i)
        capped+=int(short)
        expected_budget[t['question_id']]=1536 if short else 2048
    assert capped==int(cell['capped']) and (policy=='2048' or capped*3==len(ids))
    for r in observed:
        event=r['id'];stream=r['stream'];state=r['status'];lat=r.get('latency_s')
        worst_dispatch=max(worst_dispatch,r.get('dispatch_lag_s') or 0)
        raw_offers.add((key,event))
        status[(stream,state)]+=1;counts[stream]+=1
        good_transport=state in ('completed','no_answer')
        delivery=('timely' if lat<=p['deadline_s'] else 'late') if good_transport else 'failed'
        metrics=r.get('server_timing') or {}
        if stream=='target':
            q=r['question_id'];g=grades[(key,q)]
            if good_transport:
                part,=r['parts'];s,=part['stages'];req=s['request'];response=s['response']
                expected=int(sha256(f'{seed}:{q}:0'.encode()).hexdigest()[:8],16)%(2**31)
                assert req['seed']==expected and req['max_tokens']==expected_budget[q] and not req['stream']
                assert (req['temperature'],req['top_p'],req['top_k'],req['ignore_eos'])==(.6,.95,20,False)
                assert r['completion_tokens']==response['usage']['completion_tokens']
                choice_counts[(stage,req['max_tokens'])]+=1
                ok=arggrade(response,gold[q])
                metrics=response.get('metrics') or {}
            else:ok=False
            on_time=ok and delivery=='timely'
            assert (g['correct'],g['timely'],g['status'])==(str(ok),str(on_time),state)
            correct+=int(ok);tc+=int(on_time)
        else:
            phase_lat[r['phase']].append(lat if state=='completed' else math.inf)
            bg_good+=int(state=='completed' and lat<=p['deadline_s'])
            if state=='completed':assert r['completion_tokens']==r['lengths']['1024'][0]
        perstream_tokens[stream]+=r.get('completion_tokens') or 0
        t=timing[(key,event)]
        vals=[valid_ms(metrics,field) for field in time_fields]+[lat if good_transport else None]
        assert t['stream']==stream and t['delivery']==delivery and t['status']==state and t['phase']==r['phase']
        for field,value in zip(keys,vals):agrees(t,field,value)
        timing_groups[(cond,stream,delivery)].append(vals)
        timed_cells[(stage,stream)]+=int(all(v is not None for v in vals))
    if stage=='routing' and policy=='2048':
        for stream,n in perstream_tokens.items():demand[share,stream]+=n
    for field,value in [('timely',tc),('correct',correct),('timely_background',bg_good),('target_tokens',perstream_tokens['target']),
                        ('background_tokens',perstream_tokens['background']),('target_offers',len(target)),('background_offers',sum(map(len,phase_lat.values())))]:
        agrees(cell,field,value)
    local_pass=0
    for ph,values in phase_lat.items():
        q=quarters[(key,ph)]
        q95=sorted(values)[math.ceil(.95*len(values))-1]
        agrees(q,'unconditional_p95_s',q95 if q95<math.inf else None)
        ok=q95<=p['deadline_s']
        assert q['meets_loose']==str(ok)
        local_pass+=int(ok)
        agrees(q,'jobs',len(values))
    assert len(phase_lat)==4 and int(cell['passed_quarters'])==local_pass
    all_quarters+=4;passes[cond]+=local_pass
    server=[r for r in readlines(folder/'server.jsonl') if 'vllm:generation_tokens_total' in r.get('metrics',{})]
    wall=server[-1]['at_s']-server[0]['at_s']
    agrees(cell,'whole_server_goodput',(bg_good+tc)/wall)
    duration[cond]+=wall;timely_counts[cond]+=bg_good+tc
    if cell['power_coverage_error']:missing_power.append(list(key))

assert len(timing)==len(raw_offers)==sum(counts.values())
assert len(target_ids)==res['unique_questions'] and len(cells)==res['cells']
assert counts['target']==len(grades)==res['target_offers'] and counts['background']==res['background_offers']
assert all_quarters==len(quarters)==res['quarters']
for c in res['conditions']:
    cond=(c['stage'],c['rate'],c['shape'],c['share'],c['cache'],c['policy'])
    agrees(c,'goodput',timely_counts[cond]/duration[cond]);agrees(c,'pass_quarters',passes[cond])
assert len(res['request_timings'])==len(timing_groups)
for entry in res['request_timings']:
    cond=(entry['stage'],entry['rate'],entry['shape'],entry['share'],entry['cache'],entry['policy'])
    group=timing_groups[(cond,entry['stream'],entry['delivery'])]
    assert len(group)==entry['n'] and sum(all(x is not None for x in v) for v in group)==entry['complete_timing']
    for i,k in enumerate(keys):
        vals=[v[i] for v in group if v[i] is not None]
        assert entry['valid_'+k]==len(vals)
        agrees(entry,'median_'+k,median(vals) if vals else None)
if res['selection']:
    expected=next((rate for rate in p['loads'] if passes[('boundary',rate,'square',0,2,'2048')]<16),'r798')
    if 'boundary' in res['stages']:assert res['selection']['rate']==expected
if 'bursts' in res['stages'] and res['complete']:
    ends=[]
    for seed in p['burst_seeds']:
        a,at=shapes[seed,'short'];b,bt=shapes[seed,'long']
        assert a['longest_burst_s']<b['longest_burst_s'] and len(at)==len(bt) and at!=bt
        ends.extend([(v['first_row'],v['exclusive_endpoint_row']) for v in (a,b)])
    spans=sorted(ends+[tuple(v) for v in p['azure_reserved_inclusive']])
    assert all(a[1]<b[0] for a,b in zip(spans,spans[1:]))
if 'routing' in res['stages'] and res['complete']:
    for seed in p['routing_seeds']:
        assert subset_ids[seed,10]<subset_ids[seed,20]
    fixed_total={s:demand[s,'target']+demand[s,'background'] for s in (10,20)}
    for s in fixed_total:
        agrees(res['routing']['realized_fixed_shares'],str(s),demand[s,'target']/fixed_total[s])
    agrees(res['routing'],'relative_fixed_demand_change',fixed_total[20]/fixed_total[10]-1)
if not preview:
    assert (len(cells),all_quarters)==(64,256) and res['complete']
result=dict(raw_cells=len(cells),target_offers=counts['target'],unique_questions=len(target_ids),background_offers=counts['background'],
    individual_request_timings=len(timing),quarter_p95s=all_quarters,passing_quarters=sum(passes.values()),
    missed_quarters=all_quarters-sum(passes.values()),statuses={stream:{state:n for (s,state),n in status.items() if s==stream} for stream in counts},
    fully_timed_completions={stage:{stream:n for (s,stream),n in timed_cells.items() if s==stage} for stage in res['stages']},
    generated_actions={stage:{str(b):n for (s,b),n in choice_counts.items() if s==stage} for stage in res['stages']},
    max_dispatch_lag_s=worst_dispatch,cells_with_incomplete_power=missing_power,
    raw_source_manifest=digest(out/'raw-sources.json'),checker_sha256=digest(Path(__file__)))
write(out/'raw-validation.json',result)
print(f"Checked {len(cells)} cells, {len(target_ids)} unique questions, {len(timing)} timing records and {all_quarters} raw interval p95s.")
