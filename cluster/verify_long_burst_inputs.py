"""Check long burst replay offers against the independent clock and parent workload."""
import argparse
from collections import Counter
import csv
import gzip
from pathlib import Path

from controller_study import read, sha, verify_bundle, write
from long_burst_capacity import DURATION, INTERVAL, PEAK, RATES, SEEDS, SOURCE_SHA, TOTAL, select_windows


def check(study):
    root, parent = Path(study['root']), Path(study['previous'])
    p = read(root/'protocol.json')
    original = read(parent/'protocol.json')
    schedule = root/'source-arrivals.csv.gz'
    if (p['source_sha256']!=SOURCE_SHA or sha(schedule)!=p['schedule_sha256']
            or p['design_sha256']!=sha(root/'design.md') or p['design_sha256']!=sha(Path(study['curated_output'])/'design.md')
            or p['preparation_sha256']!=sha(root/'preparation.py')
            or p['parent_verification_sha256']!=sha(parent/'verified-results/verification.json')
            or p['seeds']!=list(SEEDS) or len(p['pairs'])!=len(SEEDS)):
        raise ValueError('Input provenance differs from the registration')
    expected_windows = select_windows(root/'downloads/burstgpt-1.csv')
    with gzip.open(schedule,'rt',newline='') as fp:
        source = list(csv.DictReader(fp))
    if len(source)!=4*4096 or len({r['source_row'] for r in source})!=len(source):
        raise ValueError('Overlapping or incomplete source excerpts')
    seen, totals, panels = set(), Counter(), []
    for i, (panel, parent_lane, (window, clock)) in enumerate(zip(p['pairs'],original['lanes'],expected_windows)):
        lane = panel['lane']
        inp = root/lane/'inputs'
        old = parent/parent_lane['name']/'inputs'
        verify_bundle(inp)
        order = list(RATES) if i in (0,3) else list(reversed(RATES))
        protocol, previous = read(inp/'protocol.json'), read(old/'protocol.json')
        if (panel['source']!=window or panel['seed']!=SEEDS[i] or sha(inp/'SHA256.json')!=panel['input_sha256']
                or sha(old/'SHA256.json')!=panel['parent_input_sha256'] or sha(inp/'design.md')!=p['design_sha256']
                or panel['order']!=order or [b['load'] for b in protocol['blocks']]!=order
                or any(protocol[k]!=previous[k] for k in ('server_command','cache_bytes','cache_tokens','target_cap',
                                                           'target_cost','policies','deadline_s'))
                or sha(inp/'calibration.json')!=sha(old/'calibration.json')):
            raise ValueError('Changed serving configuration, excerpt or pairing')
        bank = {q['id'] for q in read(inp/'questions.json')}
        if len(bank)!=423 or seen & bank or bank!=set(read(inp/'gold.json')):
            raise ValueError('Incomplete or overlapping question panels')
        seen.update(bank)
        lane_source = {int(r['source_row']):r for r in source if r['lane']==lane}
        if len(lane_source)!=len(clock):
            raise ValueError('Missing source timestamps')
        for index,tick in enumerate(clock):
            r = lane_source[window['first_row']+index]
            rel = tick-window['first_timestamp']
            if (int(r['source_second'])!=tick or float(r['offer_s'])!=45+DURATION*rel/window['source_span_s']
                    or r['phase']!=f"interval-{1+rel*12//window['source_span_s']}"):
                raise ValueError('Source clock or bin differs from the frozen arrivals')
        events, warmups = {}, {}
        for b in protocol['blocks']:
            rate = b['load']
            if (b['seed'],b['share'],b['order'])!=(SEEDS[i],10,['immediate']):
                raise ValueError('Unexpected rate, seed or serving policy')
            path = inp/'traces'/(b['tag']+'.json')
            trace, stats = read(path), panel['rates'][rate]
            old_block, = [block for block in previous['blocks'] if block['load']==rate]
            old_trace = read(old/'traces'/(old_block['tag']+'.json'))
            expected_schedule = [(45+j*INTERVAL,45+(j+1)*INTERVAL) for j in range(12)]
            if (sha(path)!=stats['trace_sha256'] or trace['prompts']!=old_trace['prompts']
                    or trace['seed']!=SEEDS[i] or trace['warmup_s']!=45 or trace['duration_s']!=DURATION
                    or [(s['start_s'],s['end_s']) for s in trace['schedule'][1:]]!=expected_schedule):
                raise ValueError('Changed trace, background prompts or interval boundaries')
            offered = [e for e in trace['events'] if e['measured']]
            warmups[rate] = [e for e in trace['events'] if not e['measured']]
            by_row = {e['source_row']:e for e in offered}
            source_rows = {k for k,r in lane_source.items() if r['stream_'+rate]}
            if (len(by_row)!=len(offered) or set(by_row)!=source_rows or
                    offered!=sorted(offered,key=lambda e:(e['at_s'],e['id']))):
                raise ValueError('Arrivals are missing, duplicated or reordered')
            for k,e in by_row.items():
                r = lane_source[k]
                if (e['id']!=f'burst-{k:07d}' or e['at_s']!=float(r['offer_s']) or e['phase']!=r['phase']
                        or e['stream']!=r['stream_'+rate]):
                    raise ValueError('The recorded slot or stream changed')
                if e['stream']=='target':
                    if e['question_id']!=r['question'] or r['question'] not in bank:
                        raise ValueError('Target differs from its frozen assignment')
                elif (e['prompt_index'],e['lengths']['1024'][0])!=(int(r['prompt_index']),int(r['background_tokens'])):
                    raise ValueError('Background payload differs from the frozen schedule')
            phases = [f'interval-{j}' for j in range(1,13)]
            ref = Counter(r['phase'] for r in lane_source.values() if r['reference_'+rate]=='True')
            bg = [e for e in offered if e['stream']=='background']
            tg = [e for e in offered if e['stream']=='target']
            old_bg = [e for e in old_trace['events'] if e['measured'] and e['stream']=='background']
            old_tg = [e for e in old_trace['events'] if e['measured'] and e['stream']=='target']
            cost = protocol['target_cost']
            tokens = sum(e['lengths']['1024'][0] for e in bg)+len(tg)*cost
            old_tokens = sum(e['lengths']['1024'][0] for e in old_bg)+len(old_tg)*cost
            if ([ref[s] for s in phases]!=stats['reference_counts'] or sum(ref.values())!=TOTAL[rate] or max(ref.values())!=PEAK[rate]
                    or [sum(e['phase']==s for e in bg) for s in phases]!=stats['background_counts']
                    or [sum(e['phase']==s for e in tg) for s in phases]!=stats['target_counts']
                    or len(bg)!=3*len(old_bg) or len(tg)!=3*len(old_tg) or len({e['question_id'] for e in tg})!=len(tg)
                    or tokens!=stats['planned_tokens'] or abs(tokens/(3*old_tokens)-1)>.01 or abs(len(tg)*cost/tokens-.1)>.01):
                raise ValueError('Reference geometry, token budget or actual cohort differs')
            events[rate] = by_row
            totals[rate] += len(offered)
        small, large = (events[k] for k in RATES)
        if warmups['r700']!=warmups['r712'] or not set(small)<set(large) or any(large[k]!=e for k,e in small.items()):
            raise ValueError('Shared requests differ between rate arms')
        panels.append(dict(lane=lane,seed=panel['seed'],common=len(small),higher_only=len(large)-len(small)))
    return dict(status='verified',source_rows=len(source),distinct_questions=len(seen),counts=dict(totals),
                measured_offers=sum(totals.values()),nested_pairs=panels,protocol_sha256=sha(root/'protocol.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    result=check(read(args.study))
    write(args.output,result)
    print(result)
