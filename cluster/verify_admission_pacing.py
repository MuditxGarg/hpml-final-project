"""Cross-check the published pacing counts directly from offers, completions and telemetry."""
import argparse
from collections import Counter, defaultdict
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
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(study, output):
    if not __debug__:
        raise RuntimeError('Verification requires Python assertions')
    root = Path(study['root'])
    inputs = root/'inputs'
    sys.path.insert(0,str(inputs/'source'))
    from answer_scoring import is_correct, last_boxed
    p, gold = read(inputs/'protocol.json'), read(inputs/'gold.json')
    cut = p['deadline_s']
    sources = read(output/'raw-sources.json')
    assert sources['inputs'] == sha(inputs/'SHA256.json')
    for files in sources['cells'].values():
        for path,expected in files.items():
            assert sha(root/path)==expected, path
    result = read(output/'result.json')
    expected_cells = {(b['seed'],b['load'],b['share'],arm) for b in p['blocks'] for arm in b['order']}
    expected_sources = {b['tag']+'/'+arm for b in p['blocks'] for arm in b['order']}
    assert len(expected_cells)==sum(len(b['order']) for b in p['blocks'])
    assert result['complete'] and result['cells']==len(expected_cells) and set(sources['cells'])==expected_sources
    def key(r):
        return int(r['seed']),r['load'],int(r['share']),r['arm']
    with (output/'targets.csv').open() as stream:
        grades = {(key(r),r['question']):r for r in csv.DictReader(stream)}
    with (output/'quarters.csv').open() as stream:
        quarters = {(key(r),r['phase']):r for r in csv.DictReader(stream)}
    with gzip.open(output/'request-timing.csv.gz','rt') as stream:
        timing = {(key(r),r['event']):r for r in csv.DictReader(stream)}
    stats, durations = defaultdict(Counter),Counter()
    seen, target_ids, prompt_lengths = set(),set(),{}
    expected_quarters = set()
    elapsed = Counter()
    warmups = 0
    for block in p['blocks']:
        trace = read(inputs/'traces'/(block['tag']+'.json'))
        for arm in block['order']:
            k = block['seed'],block['load'],block['share'],arm
            phases = {s['phase'] for s in trace['schedule'] if s['phase']!='warmup'}
            expected_quarters.update((k,phase) for phase in phases)
            cond = k[1:]
            files = sources['cells'][block['tag']+'/'+arm]
            raw_file, = [root/f for f in files if f.endswith('/jobs.jsonl')]
            raw = rows(raw_file)
            assert len(raw)==len(trace['events'])
            tele = [r['at_s'] for r in rows(raw_file.with_name('server.jsonl'))
                    if 'vllm:generation_tokens_total' in r.get('metrics',{})]
            durations[cond] += tele[-1]-tele[0]
            assert tele[-1]-tele[0] >= trace['duration_s']+trace['warmup_s']-2
            cohorts = defaultdict(list)
            for event,r in zip(trace['events'],raw):
                assert all(r[k0]==v for k0,v in event.items())
                origin = event['at_s']
                assert r['planned_admission_s']>=origin-1e-7
                if not event['measured']:
                    assert r['planned_admission_s']==origin
                    warmups+=1
                    continue
                assert trace['warmup_s']<=origin<trace['warmup_s']+trace['duration_s']
                phase = 'interval-'+str(1+int((origin-trace['warmup_s'])/50))
                assert r['phase']==phase
                rid = (k,event['id'])
                assert rid not in seen
                seen.add(rid)
                stored = timing[rid]
                assert float(stored['offered_at_s'])==origin
                complete = r['status'] in ('completed','no_answer')
                latency,downstream = float('inf'),float('inf')
                if complete:
                    latency = r['finished_at_s']-origin
                    downstream = r['finished_at_s']-r['dispatched_at_s']
                    assert r['dispatched_at_s']>=r['planned_admission_s']-1e-6
                    assert 0<=downstream<=latency and abs(float(stored['latency_s'])-latency)<1e-7
                    assert abs(float(stored['after_dispatch_s'])-downstream)<1e-7
                    elapsed[cond]+=1
                if r['stream']=='background':
                    assert not complete or r['completion_tokens']==event['lengths']['1024'][0]
                    stats[cond]['background_offers']+=1
                    stats[cond]['timely_background']+=int(r['status']=='completed' and latency<=cut)
                    cohorts[phase].append((latency,downstream))
                    continue
                q = event['question_id']
                target_ids.add(q)
                correct = False
                if complete:
                    stage, = [s for part in r['parts'] for s in part['stages']]
                    req = stage['request']
                    seed = int(hashlib.sha256(f'{k[0]}:{q}:0'.encode()).hexdigest()[:8],16) % (2**31)
                    assert req['seed']==seed and req['max_tokens']==2048 and req['ignore_eos'] is False
                    assert req['prompt']==prompt_lengths.setdefault(q,req['prompt'])
                    answer = last_boxed(stage['response']['choices'][0]['text'])
                    correct = r['status']=='completed' and answer is not None and is_correct(gold[q],answer)
                assert (grades[(k,q)]['correct']=='True')==correct
                assert (grades[(k,q)]['timely']=='True')==(correct and latency<=cut)
                stats[cond]['target_offers']+=1
                stats[cond]['correct']+=int(correct)
                stats[cond]['timely']+=int(correct and latency<=cut)
            assert set(cohorts)==phases
            for phase,observations in cohorts.items():
                rank = math.ceil(.95*len(observations))-1
                raw95,after95 = [sorted(v)[rank] for v in zip(*observations)]
                published = quarters[(k,phase)]
                if math.isfinite(raw95):
                    assert abs(float(published['unconditional_p95_s'])-raw95)<1e-7
                else:
                    assert not published['unconditional_p95_s']
                assert (published['meets_loose']=='True')==(raw95<=cut)
                assert (published['after_dispatch_pass']=='True')==(after95<=cut)
                stats[cond]['passed']+=int(raw95<=cut)
                stats[cond]['after_dispatch_passed']+=int(after95<=cut)
                stats[cond]['extra_dispatch_only_passes']+=int(after95<=cut<raw95)
    assert len(timing)==len(seen)==result['measured_requests']
    assert len(grades)==result['targets'] and len(target_ids)==result['distinct_questions']
    assert set(quarters)==expected_quarters and len(quarters)==result['quarters']
    expected_conditions = {k[1:] for k in expected_cells}
    published_conditions = {(c['load'],c['share'],c['arm']) for c in result['conditions']}
    assert published_conditions==expected_conditions and len(published_conditions)==len(result['conditions'])
    for c in result['conditions']:
        k = c['load'],c['share'],c['arm']
        totals = stats[k]
        for field in ('passed','after_dispatch_passed','extra_dispatch_only_passes','background_offers',
                      'timely_background','target_offers','correct','timely'):
            assert c[field]==totals[field],(k,field)
        goodput = (totals['timely_background']+totals['timely'])/durations[k]
        assert math.isclose(c['goodput'],goodput,abs_tol=1e-10)
    record = dict(status='verified', cells=result['cells'], registered_blocks=len(p['blocks']),
        matched_triplets=sum(len(b['order'])==3 for b in p['blocks']), conditions_checked=len(expected_conditions),
        original_offers_checked=len(seen), warmup_offers_checked=warmups, transported_timestamps_checked=sum(elapsed.values()),
        graded_target_offers=len(grades), distinct_target_questions=len(target_ids), original_interval_checks=len(quarters),
        immediate_and_paced_conditions=len(result['conditions']), raw_files_sha256_checked=sum(map(len,sources['cells'].values())),
        results_sha256=sha(output/'result.json'))
    (output/'verification.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    verify(read(args.study),args.output)
