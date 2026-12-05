"""Create paired held-out Azure arrivals and token-matched controllable workloads."""
from collections import Counter
import csv
from itertools import groupby
from pathlib import Path
import random

from controller_study import read, write
from prepare_cap_ablation import timestamp_ticks


def azure_windows(csv_path, reserved, count):
    with Path(csv_path).open(newline='') as stream:
        times=[timestamp_ticks(r['TIMESTAMP']) for r in csv.DictReader(stream)]
    if times!=sorted(times):
        raise ValueError('Azure timestamps are out of order')
    # Include the right endpoint used for time scaling in every exclusion.
    edges=[(-1,-1),*reserved,(len(times),len(times))]
    candidates=[]
    for (_,left),(right,_) in zip(edges,edges[1:]):
        for start in range(left+1,right-count,count+1):
            stop=start+count
            span=times[stop]-times[start]
            if span<=0 or times[stop-1]>=times[stop]:continue
            offsets=[200*(x-times[start])/span for x in times[start:stop]]
            bins=[0]*100
            for val in offsets:bins[min(99,int(val/2))]+=1
            threshold=1.25*count/100
            longest=max((sum(1 for _ in group) for active,group in groupby(x>=threshold for x in bins) if active),default=0)*2
            peak10=max(sum(bins[k:k+5]) for k in range(96))
            candidates.append(dict(first_row=start,exclusive_endpoint_row=stop,source_span_s=span/1e7,
                    longest_burst_s=longest,peak_10s_offers=peak10,peak_2s_offers=max(bins),
                    mean_offers_per_s=count/200,offsets=offsets))
    if len(candidates)<8:
        raise ValueError('Fewer than eight independent held-out Azure excerpts')
    ranked=sorted(candidates,key=lambda c:(c['longest_burst_s'],c['peak_10s_offers'],c['first_row']))
    chosen=list(zip(ranked[:4],ranked[-4:]))
    if any(a['longest_burst_s']>=b['longest_burst_s'] for a,b in chosen):
        raise ValueError('Selected traces lack a longer sustained burst in each matched pair')
    return chosen


def azure_trace(base, window, shape):
    measured=[r for r in base['events'] if r['measured']]
    if len(window['offsets'])!=len(measured):raise ValueError('Recorded and workload counts differ')
    warm=base['warmup_s']
    events=[r for r in base['events'] if not r['measured']]
    for e,t in zip(measured,window['offsets']):
        events.append(dict(e,at_s=warm+t,phase=f'interval-{1+int(t/50)}'))
    source={k:v for k,v in window.items() if k!='offsets'}
    return dict(base,events=events,shape=shape,azure_window=source,
                recorded_source=dict(name='Held-out Azure conversation invocation offsets', first_row=window['first_row']),
                target_arrival_definition='Preassigned target slots in held-out Azure offsets',
                background_arrival_definition='Held-out Azure timestamp offsets scaled to a 200-second window')


def allocate(total, weights):
    raw=[total*w/sum(weights) for w in weights]
    counts=[int(v) for v in raw]
    for i in sorted(range(len(raw)),key=lambda i:(counts[i]-raw[i],i))[:total-sum(counts)]:
        counts[i]+=1
    return counts


def output_tokens(event):
    return event['lengths']['1024'][0]


def routing_traces(base, pool, mean_tokens):
    seed=base['seed']
    quarters=[]
    for i in range(4):
        rows=[e for e in base['events'] if e['phase']==f'interval-{i+1}']
        bg=[r for r in rows if r['stream']=='background']
        random.Random(f'{seed}:routing-background:{i}').shuffle(bg)
        demand=sum(output_tokens(e) for e in bg)+sum(e['stream']=='target' for e in rows)*mean_tokens
        quarters.append((bg,demand))
    weights=[q[1] for q in quarters]
    target_counts={share:allocate(3*round(share/100*sum(weights)/mean_tokens/3),weights) for share in [10,20]}
    if sum(target_counts[20])>len(pool):raise ValueError('Frozen question pool exhausted')
    traces={}
    scale=base['duration_s']/4
    target_sets=[]
    pos=0
    for i,n in enumerate(target_counts[20]):
        rng=random.Random(f'{seed}:routing-targets:{i}')
        events=[dict(id=f'route-target-{i}-{j}',question_id=pool[pos+j],stream='target',
                     at_s=base['warmup_s']+scale*(i+(j+rng.random())/n),phase=f'interval-{i+1}',
                     measured=True,phase_rate='recorded') for j in range(n)]
        pos+=n
        low_indices=set(random.Random(f'{seed}:routing-subset:{i}').sample(range(n),target_counts[10][i]))
        target_sets.append({10:[e for j,e in enumerate(events) if j in low_indices],20:events})
    for share,counts in target_counts.items():
        events=[e for e in base['events'] if not e['measured']]
        planned=[]
        for i,(bg,reference) in enumerate(quarters):
            needed=reference-counts[i]*mean_tokens
            prefix=[0]
            for e in bg:prefix.append(prefix[-1]+output_tokens(e))
            take=min(range(len(prefix)),key=lambda j:abs(prefix[j]-needed))
            total=prefix[take]+counts[i]*mean_tokens
            if abs(total/reference-1)>.01:raise ValueError('Planned quarter demand mismatch')
            events.extend(bg[:take]);events.extend(target_sets[i][share])
            planned.append(dict(phase=i+1,background_requests=take,target_requests=counts[i],background_tokens=prefix[take],
                         predicted_target_tokens=counts[i]*mean_tokens,predicted_total_tokens=total,reference_total_tokens=reference))
        traces[share]=dict(base,events=sorted(events,key=lambda e:(e['at_s'],e['id'])),
            predicted_target_share=share/100,target_count=sum(counts),target_rate=sum(counts)/base['duration_s'],
            planned_quarters=planned,target_arrival_definition='Seeded stratified slots proportional to planned quarter output demand')
    return traces


def freeze_options(study, extension):
    inputs=Path(study['root'])/'inputs';p=read(inputs/'protocol.json');prov=read(inputs/'provenance.json')
    options=extension/'options';options.mkdir()
    catalog={}
    for rate,(high,low) in p['all_rates'].items():
        directory=options/rate;directory.mkdir()
        windows=azure_windows(inputs/'azure.csv',p['azure_reserved_inclusive'],2*(high+low)+48)
        burst_blocks=[]
        for i,(seed,pair) in enumerate(zip(p['burst_seeds'],windows)):
            base=read(inputs/'traces'/f'{seed}-{rate}.json')
            for shape,window in zip(['short','long'],pair):
                write(directory/f'{seed}-{shape}.json',azure_trace(base,window,shape))
            cells=[(1,'short'),(1,'long'),(2,'short'),(2,'long')]
            ordered=[cells[(j+i)%4] for j in (0,1,3,2)]
            burst_blocks.append(dict(tag=str(seed),seed=seed,cells=[dict(name=f'{shape}-x{factor}',cache=factor,
                       policy='2048',trace=f'{seed}-{shape}.json',shape=shape) for factor,shape in ordered]))
        routing_blocks=[]
        names=['2048','queue-midpoint','blind-midpoint']
        first=[(0,1,2),(1,2,0),(2,0,1),(0,2,1)]
        second=[(2,1,0),(0,2,1),(1,0,2),(1,0,2)]
        for i,seed in enumerate(p['routing_seeds']):
            base=read(inputs/'traces'/f'{seed}-{rate}.json')
            for share,t in routing_traces(base,prov['questions_by_seed'][str(seed)],p['predicted_target_tokens']).items():
                write(directory/f'{seed}-s{share}.json',t)
        for turn in range(2):
            for i,seed in enumerate(p['routing_seeds']):
                share=20 if (i+turn)%2 else 10
                order=(first if share==10 else second)[i]
                routing_blocks.append(dict(tag=f'{seed}-s{share}',seed=seed,share=share,cells=[
                    dict(name=names[j],cache=2,policy=names[j],trace=f'{seed}-s{share}.json') for j in order]))
        catalog[rate]=dict(bursts=burst_blocks,routing=routing_blocks,azure_windows=[[
            {k:v for k,v in w.items() if k!='offsets'} for w in pair] for pair in windows])
    write(extension/'catalog.json',catalog)
