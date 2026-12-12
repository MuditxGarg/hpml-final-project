"""Bound concurrent token generation on the peer GPU during the archived L40S pause."""
import argparse
from datetime import datetime, timezone
from pathlib import Path

from check_generation_progress import longest_window
from controller_study import read, sha, write
from report_cap_ablation import json_rows


def clock_bounds(jobs, samples):
    # vLLM sets the completion response's integer Unix 'created' during the request.
    observations = [(s['response']['created'], r['dispatched_at_s'], r['finished_at_s'])
                    for r in jobs for p in r.get('parts', []) for s in p['stages']
                    if 'created' in s.get('response',{}) and r.get('finished_at_s') is not None]
    client_lo = max(created-finished for created, _, finished in observations)
    client_hi = min(created+1-dispatch for created, dispatch, _ in observations)
    total = 'vllm:generation_tokens_total'
    if client_lo>client_hi or samples[0]['metrics'][total]!=0 or samples[0]['metrics']['vllm:num_requests_running']!=0:
        raise ValueError('Inconsistent wall-clock bounds or the new server was already active')
    positive = next(i for i,r in enumerate(samples) if r.get('metrics',{}).get(total,0)>0)
    # The sampler started before replay. Replay had started by the time the first
    # positive counter read finished, which precedes the next poll on that thread.
    lag_bound = samples[positive+1]['at_s']
    return dict(responses=len(observations), client_lo=client_lo, client_hi=client_hi,
                sampler_lo=client_lo-lag_bound, sampler_hi=client_hi, start_lag_bound_s=lag_bound)


def check(study, output):
    root, report = Path(study['root']), Path(study['curated_output'])
    sources = read(report/'raw-sources.json')['cells']
    accounting = read(report/'accounting.json')['jobs']
    devices, runs, clocks, hashes, created = {}, {}, {}, {}, {}
    for tag in ('20261701-r725-s20', '20261702-r700-s10'):
        files = sources[tag+'/immediate']
        for path, digest in files.items():
            if sha(root/path)!=digest:
                raise ValueError('Raw evidence changed: '+path)
        def one(suffix):
            path, = [p for p in files if p.endswith('/'+suffix)]
            return root/path
        receipt = read(one('done.json'))
        samples = json_rows(one('server.jsonl'))
        jobs = json_rows(one('jobs.jsonl'))
        clocks[tag] = clock_bounds(jobs, samples)
        created[tag] = [(r['question_id'], stage['response']['created']) for r in jobs
                        if r['stream']=='target' and r['measured'] for part in r.get('parts',[])
                        for stage in part['stages'] if 'created' in stage.get('response',{})]
        runs[tag] = samples
        devices[tag] = dict(job=receipt['job'], gpu_uuid=receipt['uuid'], node=accounting[receipt['job']]['NodeList'])
        hashes.update(files)
    target, peer = runs
    if devices[target]['node']!=devices[peer]['node'] or devices[target]['gpu_uuid']==devices[peer]['gpu_uuid']:
        raise ValueError('Expected concurrent workloads on two GPUs of the same node')
    window = longest_window(runs[target],45,245)
    if not window:
        raise ValueError('Archived pause is missing')
    first, last = window[0][0], window[-1][0]
    next_poll = next(r['at_s'] for r in runs[target] if r['at_s']>first)
    # A metrics read lies between its poll start and the subsequent poll start.
    start = clocks[target]['sampler_hi']+next_poll
    end = clocks[target]['sampler_lo']+last
    if start>=end:
        raise ValueError('Wall clocks do not identify an unambiguous overlap')
    inside = [(r['at_s'], r['metrics']['vllm:generation_tokens_total'])
              for r,nxt in zip(runs[peer],runs[peer][1:])
              if clocks[peer]['sampler_lo']+r['at_s']>=start and clocks[peer]['sampler_hi']+nxt['at_s']<=end]
    if len(inside)<2:
        raise ValueError('Too few peer counter readings inside the incident')
    api_activity = {}
    for tag, timestamps in created.items():
        in_window = [(q,t) for q,t in timestamps if start<=t and t+1<=end]
        api_activity[tag] = dict(distinct_target_requests=len({q for q,_ in in_window}),
                                 distinct_logged_seconds=len({t for _,t in in_window}))
    stamp=lambda t:datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='milliseconds')
    write(output, dict(original_study=root.name, devices=devices, clocks=clocks,
          exact_observed_flat_s=last-first, affected_generation_counter=window[0][1],
          conservative_overlap_utc=[stamp(start),stamp(end)], conservative_overlap_s=end-start,
          peer_counter_observations=inside, minimum_peer_tokens=inside[-1][1]-inside[0][1],
          api_target_creation=api_activity, raw_sources_sha256=hashes))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    check(read(args.study),args.output)
