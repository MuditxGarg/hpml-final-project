"""Recheck the published 50-second background p95 at every whole-second start."""
import argparse
from bisect import bisect_left
import csv
import gzip
import json
import math
from pathlib import Path


def read_rows(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', newline='') as stream:
        return list(csv.DictReader(stream))


def write_rows(path, rows):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'wt', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def percentile(values):
    return sorted(values)[math.ceil(.95*len(values))-1]


def analyze(report, output):
    spec = json.loads((report/'protocol.json').read_text())
    baseline = read_rows(report/'intervals.csv')
    requests = read_rows(report/'request-timing.csv.gz')
    source = read_rows(report/'source-arrivals.csv.gz')
    width, duration, warm, deadline = (spec[k] for k in ('interval_s','measurement_s','warmup_s','deadline_s'))
    detail, summary = [], []
    for lane, rate in sorted({(r['lane'],r['load']) for r in requests}):
        group = sorted((r for r in requests if r['lane']==lane and r['load']==rate),
                       key=lambda r:float(r['offered_at_s']))
        observed = sorted(float(r['offer_s']) for r in source if r['lane']==lane and r['reference_'+rate]=='True')
        times = [float(r['offered_at_s']) for r in group]
        aligned = {int(r['phase'].split('-')[-1]):r for r in baseline if r['lane']==lane and r['load']==rate}
        if len(aligned)!=duration//width:
            raise ValueError('Missing registered intervals')
        windows = []
        for start in range(duration-width+1):
            a,b = warm+start,warm+start+width
            subset = group[bisect_left(times,a):bisect_left(times,b)]
            bg = [r for r in subset if r['stream']=='background']
            latency = [float(r['finished_at_s'])-float(r['offered_at_s']) if r['status']=='completed'
                       else math.inf for r in bg]
            if not latency:
                raise ValueError('Empty rolling background cohort')
            p95 = percentile(latency)
            passes = p95<=deadline
            if start%width==0:
                old = aligned[start//width+1]
                stored = float(old['unconditional_p95_s']) if old['unconditional_p95_s'] else math.inf
                if not math.isclose(p95,stored) or (old['meets_loose']=='True')!=passes:
                    raise ValueError('The aligned window must reproduce the registered result')
            count = bisect_left(observed,b)-bisect_left(observed,a)
            queue = [float(r['engine_queue_s']) for r in bg if r['engine_queue_s']]
            windows.append(dict(lane=lane, load=rate, start_s=start, end_s=start+width,
                                reference_rps=count/width, actual_rps=len(subset)/width,
                                background_offers=len(bg), background_p95_s=p95,meets_deadline=passes,
                                engine_queue_p95_s=percentile(queue) if queue else None))
        worst = max(windows,key=lambda r:r['background_p95_s'])
        misses = [r for r in windows if not r['meets_deadline']]
        summary.append(dict(lane=lane,load=rate,windows=len(windows),missed_starts=len(misses),
                       aligned_misses=sum(r['start_s']%width==0 for r in misses),worst_start_s=worst['start_s'],
                       worst_p95_s=worst['background_p95_s'],worst_reference_rps=worst['reference_rps'],
                       worst_engine_queue_p95_s=worst['engine_queue_p95_s']))
        detail.extend(windows)
    output.mkdir(parents=True,exist_ok=True)
    write_rows(output/'rolling-windows.csv.gz',detail)
    write_rows(output/'window-sensitivity.csv',summary)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    for row in analyze(args.report,args.output):
        print(row)
