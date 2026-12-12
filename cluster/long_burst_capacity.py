"""Freeze nested L40S workloads on independent BurstGPT arrival excerpts."""
import argparse
from array import array
from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
from pathlib import Path
import random
import shutil

from capacity_workloads import allocate, output_tokens
from controller_study import read, sha, verify_bundle, write


SOURCE_URL = 'https://raw.githubusercontent.com/HPMLL/BurstGPT/d895a53bb7b8ec137d0d2fe203b335835a78c10a/data/BurstGPT_1.csv'
SOURCE_SHA = '46fc9480ef0b748ecb2b51d512ff08c196b031782cbe6f78e28044d768e86d5a'
RATES = ('r700', 'r712')
SEEDS = (20262001, 20262002, 20262003, 20262004)
DURATION, INTERVAL, WINDOW = 600, 50, 4096
PEAK = {'r700': 350, 'r712': 356}
TOTAL = {'r700': 2826, 'r712': 2874}


def select_windows(path, *, excluded=(), seed_base=20262010):
    if sha(path) != SOURCE_SHA:
        raise ValueError('BurstGPT source checksum mismatch')
    with path.open(newline='') as stream:
        clock = array('q', (int(row['Timestamp']) for row in csv.DictReader(stream)))
    if len(clock) != 1429737 or any(a > b for a,b in zip(clock, clock[1:])):
        raise ValueError('Expected the ordered first BurstGPT release file')
    windows = []
    for index in range(4):
        candidates = []
        for first in range(index*len(clock)//4, (index+1)*len(clock)//4-WINDOW+1, 512):
            if any(first <= end and first+WINDOW > start for start,end in excluded):
                continue
            excerpt = clock[first:first+WINDOW]
            span = excerpt[-1]-excerpt[0]+1
            ten = [0]*60
            for tick in excerpt:
                ten[(tick-excerpt[0])*60//span] += 1
            bins = [sum(ten[j:j+5]) for j in range(0,60,5)]
            largest, second = sorted(bins, reverse=True)[:2]
            if (abs(largest/(WINDOW/12)-PEAK['r712']/(TOTAL['r712']/12)) <= .045 and largest-second >= 18
                    and min(bins) >= 70 and max(ten)/(WINDOW/60) >= 1.6):
                candidates.append(first)
        if not candidates:
            raise ValueError(f'No suitable arrival excerpt in stratum {index+1}')
        first = random.Random(seed_base+index).choice(candidates)
        excerpt = clock[first:first+WINDOW]
        span = excerpt[-1]-excerpt[0]+1
        windows.append((dict(stratum=index+1, candidates=len(candidates), selection_seed=seed_base+index,
                             first_row=first, last_row=first+WINDOW-1, first_timestamp=excerpt[0],
                             exclusive_end_timestamp=excerpt[-1]+1, source_span_s=span), excerpt))
    return windows


def reference_counts(source_counts):
    peak = source_counts.index(max(source_counts))
    other = source_counts[:peak]+source_counts[peak+1:]
    high = allocate(TOTAL['r712']-PEAK['r712'], other)
    high.insert(peak, PEAK['r712'])
    reductions = allocate((TOTAL['r712']-TOTAL['r700'])-(PEAK['r712']-PEAK['r700']), other)
    reductions.insert(peak, PEAK['r712']-PEAK['r700'])
    low = [h-d for h,d in zip(high,reductions)]
    counts = {'r700': low, 'r712': high}
    if any(max(v)!=PEAK[k] or sum(v)!=TOTAL[k] or min(v)<1 for k,v in counts.items()):
        raise ValueError('Source shape cannot accommodate the registered peaks')
    return counts


def stream_counts(totals, weights):
    high = allocate(totals['r712'], weights)
    remove = allocate(totals['r712']-totals['r700'], weights)
    return {'r712':high, 'r700':[h-d for h,d in zip(high,remove)]}


def question_panels(inputs, target_count):
    questions, gold = {}, {}
    for path in inputs:
        verify_bundle(path)
        source_questions = {q['id']:q for q in read(path/'questions.json')}
        source_gold = read(path/'gold.json')
        if source_questions.keys()!=source_gold.keys() or source_questions.keys() & questions.keys():
            raise ValueError('The two archived question banks must have distinct IDs and matching gold answers')
        questions.update(source_questions)
        gold.update(source_gold)
    levels = [sorted(q for q in questions if questions[q]['level']==i) for i in range(1,6)]
    sizes = allocate(4*target_count, list(map(len,levels)))
    selected = []
    for level, (ids, count) in enumerate(zip(levels,sizes),1):
        selected.extend(random.Random(f'long-burst-level-{level}').sample(ids,count))
    panels = [selected[i::4] for i in range(4)]
    for seed, panel in zip(SEEDS,panels):
        random.Random(f'long-burst-pool-{seed}').shuffle(panel)
    return questions, gold, panels


def make_pair(seed, info, excerpt, parents, pool, cost):
    warm = parents['r712']['warmup_s']
    schedule = [parents['r712']['schedule'][0], *[dict(phase=f'interval-{i+1}',period='recorded',rate_label='recorded',
                rate_rps=None,start_s=warm+INTERVAL*i,end_s=warm+INTERVAL*(i+1)) for i in range(DURATION//INTERVAL)]]
    groups = [[] for _ in schedule[1:]]
    source = {}
    for index, tick in enumerate(excerpt):
        offset = tick-info['first_timestamp']
        b = offset*len(groups)//info['source_span_s']
        row = info['first_row']+index
        groups[b].append(row)
        source[row] = dict(source_row=row,source_second=tick,offer_s=warm+DURATION*offset/info['source_span_s'],
                           phase=schedule[b+1]['phase'],reference_r700=False,reference_r712=False,
                           stream_r700='',stream_r712='',question='',prompt_index='',background_tokens='')
    ref = reference_counts(list(map(len,groups)))
    background = {k:[e for e in t['events'] if e['measured'] and e['stream']=='background'] for k,t in parents.items()}
    bg_n = stream_counts({k:3*len(v) for k,v in background.items()}, ref['r712'])
    target_n = stream_counts({k:3*t['target_count'] for k,t in parents.items()}, ref['r712'])
    if sum(target_n['r712'])!=len(pool):
        raise ValueError('Question pool does not match the target offer geometry')
    payloads = background['r712']*3
    random.Random(f'long-burst-bg-{seed}').shuffle(payloads)
    payload_iter, target_iter = iter(payloads), iter(pool)
    warm_events = [e for e in parents['r712']['events'] if not e['measured']]
    events = {k:list(warm_events) for k in RATES}
    for b, group in enumerate(groups):
        random.Random(f'long-burst-slots-{seed}-{b}').shuffle(group)
        if len(group)<max(ref['r712'][b], bg_n['r712'][b]+target_n['r712'][b]):
            raise ValueError('Insufficient source rows for actual or reference arrivals')
        for rate in RATES:
            for row in group[:ref[rate][b]]:
                source[row]['reference_'+rate] = True
        split = bg_n['r712'][b]
        for stream, slots, counts in [('background',group[:split],bg_n),
                                      ('target',group[split:split+target_n['r712'][b]],target_n)]:
            for pos, row in enumerate(slots):
                mark = source[row]
                e = dict(id=f'burst-{row:07d}',source_row=row,at_s=mark['offer_s'],phase=mark['phase'],
                         phase_rate='recorded',measured=True,stream=stream)
                if stream=='target':
                    e['question_id'] = mark['question'] = next(target_iter)
                else:
                    old = next(payload_iter)
                    e['prompt_index'] = mark['prompt_index'] = old['prompt_index']
                    e['lengths'] = old['lengths']
                    mark['background_tokens'] = output_tokens(e)
                for rate in RATES:
                    if pos < counts[rate][b]:
                        events[rate].append(e)
                        mark['stream_'+rate] = stream
    traces, stats = {}, {}
    for rate in RATES:
        bg = [r for r in events[rate] if r['measured'] and r['stream']=='background']
        targets = sum(target_n[rate])
        planned = sum(output_tokens(r) for r in bg)+targets*cost
        parent_tokens = 3*sum(output_tokens(r) for r in background[rate])+targets*cost
        share = targets*cost/planned
        if abs(planned/parent_tokens-1)>.01 or abs(share-.10)>.01:
            raise ValueError('Historical work budget or target share changed')
        parent = parents[rate]
        traces[rate] = dict(version=parent['version'],experiment='L40S long bursty arrivals',seed=seed,
                warmup_s=warm,duration_s=DURATION,schedule=schedule,prompts=parent['prompts'],
                max_n=1,background_rate=None,target_rate=targets/DURATION,target_count=targets,
                predicted_target_share=share,lengths_sha256=parent['lengths_sha256'],load_level=rate,
                recorded_source=dict(name='BurstGPT',**info),events=sorted(events[rate],key=lambda e:(e['at_s'],e['id'])))
        stats[rate] = dict(reference_counts=ref[rate],background_counts=bg_n[rate],target_counts=target_n[rate],
                           background_tokens=sum(map(output_tokens,bg)),planned_target_share=share,
                           planned_tokens=planned,parent_token_ratio=planned/parent_tokens)
    return traces, stats, list(source.values())


def prepare(study):
    root, previous, dest = (Path(study[k]) for k in ('root','previous','curated_output'))
    checked = read(previous/'verified-results/verification.json')
    if checked['status']!='verified' or not checked['midpoint_candidate']:
        raise ValueError('Expected the verified square-wave midpoint comparison')
    parent_registry = read(previous/'protocol.json')
    confirmation = Path(read(previous/'study.json')['previous'])
    capacity = Path(read(confirmation/'study.json')['previous'])
    windows = select_windows(root/'downloads/burstgpt-1.csv')
    questions, gold, panels = question_panels([confirmation/'fresh-1/inputs',capacity/'inputs'],423)
    shutil.copyfile(dest/'design.md', root/'design.md')
    shutil.copyfile(Path(__file__),root/'preparation.py')
    specs, ledger = [], []
    for index, (seed, pool, (info, excerpt), old) in enumerate(zip(SEEDS,panels,windows,parent_registry['lanes'])):
        parent_inputs = previous/old['name']/'inputs'
        verify_bundle(parent_inputs)
        if sha(parent_inputs/'SHA256.json')!=old['input_sha256']:
            raise ValueError('The prior workload changed')
        p = read(parent_inputs/'protocol.json')
        parents = {b['load']:read(parent_inputs/'traces'/(b['tag']+'.json')) for b in p['blocks']}
        traces, stats, rows = make_pair(seed,info,excerpt,parents,pool,p['target_cost'])
        name = f'pair-{index+1}'
        lane, inp = root/name, root/name/'inputs'
        (inp/'traces').mkdir(parents=True)
        for directory in ('source','cluster'):
            shutil.copytree(parent_inputs/directory,inp/directory,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        shutil.copyfile(parent_inputs/'calibration.json',inp/'calibration.json')
        shutil.copyfile(root/'design.md',inp/'design.md')
        write(inp/'questions.json',[questions[q] for q in pool])
        write(inp/'gold.json',{q:gold[q] for q in pool})
        order = list(RATES) if index in (0,3) else list(reversed(RATES))
        blocks = [dict(tag=f'{seed}-{rate}-s10',load=rate,seed=seed,share=10,order=['immediate']) for rate in order]
        for b in blocks:
            path = inp/'traces'/(b['tag']+'.json')
            write(path,traces[b['load']])
            stats[b['load']]['trace_sha256'] = sha(path)
        p.pop('quarter_background_counts',None)
        p.update(seeds=[seed],blocks=blocks,loads={k:dict(reference_peak_rps=PEAK[k]/INTERVAL,
                 reference_mean_rps=TOTAL[k]/DURATION) for k in RATES},interval_s=INTERVAL)
        write(inp/'protocol.json',p)
        write(inp/'SHA256.json',{str(v.relative_to(inp)):sha(v) for v in sorted(inp.rglob('*')) if v.is_file()})
        verify_bundle(inp)
        write(lane/'study.json',dict(root=str(lane),assets=study['assets']))
        specs.append(dict(lane=name,seed=seed,order=order,source=info,rates=stats,
                          input_sha256=sha(inp/'SHA256.json'),parent_input_sha256=old['input_sha256']))
        ledger.extend(dict(lane=name,**row) for row in rows)
    with gzip.open(root/'source-arrivals.csv.gz','wt',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(ledger[0]))
        writer.writeheader()
        writer.writerows(ledger)
    write(root/'protocol.json',dict(registered_utc=datetime.now(timezone.utc).isoformat(),source_url=SOURCE_URL,
          source_sha256=SOURCE_SHA,source_rows=1429737,source_license='CC BY 4.0',source_attribution='Wang et al., BurstGPT, KDD 2025',
          design_sha256=sha(root/'design.md'),preparation_sha256=sha(root/'preparation.py'),schedule_sha256=sha(root/'source-arrivals.csv.gz'),
          parent_verification_sha256=sha(previous/'verified-results/verification.json'),deadline_s=p['deadline_s'],
          warmup_s=45,measurement_s=DURATION,interval_s=INTERVAL,seeds=list(SEEDS),pairs=specs))
    print(f'Froze {len(specs)} paired excerpts and {len(ledger)} source rows.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    prepare(read(parser.parse_args().study))
