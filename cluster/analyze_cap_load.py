"""Check whether the observed effect of a fixed generation cap changes with recent offered load."""
import argparse
from bisect import bisect_left
import csv
import hashlib
from pathlib import Path

import numpy as np

from controller_study import read, write, sha
from controller_report import save_csv
from report_cap_ablation import ARMS, LABEL, finite_interval, interval


def classify(events, seed, seconds=10):
    background = sorted(e['at_s'] for e in events if e['stream']=='background')
    ranked = []
    for e in events:
        if e['stream']=='target' and e['measured']:
            t, q = e['at_s'], e['question_id']
            count = bisect_left(background,t) - bisect_left(background,t-seconds)
            tie = hashlib.sha256(f'{seed}:{q}:load-rank'.encode()).hexdigest()
            ranked.append((count, tie, q))
    if not ranked or len(ranked) % 2:
        raise ValueError('The paired workload requires an even, positive number of target arrivals')
    return {q:dict(recent_background=count, busier=idx>=len(ranked)//2)
            for idx,(count,_,q) in enumerate(sorted(ranked))}


def estimate(records, draws=10_000, seed=20261214):
    """Keep allocation, outcome and denominator together when resampling each question."""
    rng = np.random.default_rng(seed)
    point = np.zeros((2,len(ARMS),3))
    sampled = np.zeros((draws, *point.shape))
    for panel in sorted({r['panel'] for r in records}):
        group = [r for r in records if r['panel']==panel]
        idx = {q:i for i,q in enumerate(sorted({r['question'] for r in group}))}
        data = np.zeros((len(idx), *point.shape))
        for r in group:
            data[idx[r['question']],int(r['busier']),ARMS.index(r['arm'])] += [1,r['timely'],r['gpu_s']]
        if not np.all(data.sum(axis=1)[:,:,0]==2) or not np.all(data[:,:,:,0]==data[:,:,0:1,0]):
            raise ValueError('Expected two balanced, load-matched observations per target and strategy')
        point += data.sum(axis=0)
        mult = rng.multinomial(len(idx), [1/len(idx)]*len(idx),size=draws)
        sampled += (mult @ data.reshape(len(idx),-1)).reshape(sampled.shape)

    def effects(values, arm):
        with np.errstate(invalid='ignore',divide='ignore'):
            accuracy = values[...,1]/values[...,0]
            efficiency = values[...,1]/values[...,2]
            return {'accuracy':accuracy[...,arm]-accuracy[...,0],
                    'relative_efficiency':efficiency[...,arm]/efficiency[...,0]-1}

    conditions = {}
    for i,load in enumerate(('quieter','busier')):
        conditions[load] = {}
        for a,arm in enumerate(ARMS):
            n, timely, cost = point[i,a]
            conditions[load][arm] = dict(jobs=int(n),timely=int(timely),accuracy=float(timely/n),
                                         attributed_gpu_s=float(cost),efficiency=float(timely/cost) if cost else None)
    contrasts = {}
    for a,arm in enumerate(ARMS[1:],start=1):
        observed, samples = effects(point,a), effects(sampled,a)
        contrasts[arm] = {}
        for metric,p in observed.items():
            boot = samples[metric]
            stats = {name:finite_interval(p[j],boot[:,j]) for j,name in enumerate(('quieter','busier'))}
            stats['busier_minus_quieter'] = finite_interval(p[1]-p[0],boot[:,1]-boot[:,0])
            contrasts[arm][metric] = stats
    return dict(conditions=conditions, contrasts=contrasts)


def analyze(study):
    root, out = (Path(study[k]) for k in ('root','curated_output'))
    primary = read(out/'result.json')
    if primary['status']!='complete':
        raise ValueError('This secondary comparison requires all six complete blocks')
    workload = {}
    for s in primary['seeds']:
        trace = root/f'attempt-1/runs/seed-{s}/seed-{s}-recorded/trace.json'
        workload.update({(s,q):attributes for q,attributes in classify(read(trace)['events'],s).items()})
    with (out/'target-stages.csv').open() as f:
        rows = [dict(seed=int(r['seed']),panel=int(r['panel']),question=r['question'],arm=r['arm'],
                     timely=int(r['timely']),gpu_s=float(r['gpu_s']),**workload[int(r['seed']),r['question']]) for r in csv.DictReader(f)]
    if len(rows)!=len(workload)*len(ARMS) or len(rows)!=primary['target_decisions']:
        raise ValueError('Mismatch between classified offers and measured arms')
    result = estimate(rows)
    exposure = [dict(seed=s,question=q,**v) for (s,q),v in sorted(workload.items())]
    counts = {}
    for i,name in enumerate(('quieter','busier')):
        values = [v['recent_background'] for v in exposure if int(v['busier'])==i]
        counts[name] = dict(n=len(values), min=min(values),median=float(np.median(values)),max=max(values))
    result.update(recent_background_counts=counts,seeds=primary['seeds'],questions=primary['questions'],
                  target_stages_sha256=sha(out/'target-stages.csv'),script_sha256=sha(Path(__file__)),
                  design_sha256=sha(out/'load-strata-design.md'),draws=10_000,analysis_seed=20261214)
    write(out/'load-strata.json',result)
    save_csv(out/'load-strata-offers.csv',exposure)

    lines=['# Fixed-budget performance by recent offered load','',
           f'Each traffic block contributes equal numbers of quieter and busier target arrivals. Across all six blocks, '
           f'the median number of background arrivals in the preceding ten seconds was {counts["quieter"]["median"]:g} in the quieter half '
           f'and {counts["busier"]["median"]:g} in the busier half.', '',
           '| Arrival group | Strategy | Timely correct / offered | Timely correct / attributed GPU-s |',
           '|---|---|---:|---:|']
    for group,conditions in result['conditions'].items():
        for arm,a in conditions.items():
            lines.append(f'| {group.capitalize()} | {LABEL[arm]} | {a["timely"]}/{a["jobs"]} | {a["efficiency"]:.3f} |')
    lines += ['', '## Change from standard, busier half minus quieter half', '',
              '| Fixed strategy | Difference in timely accuracy effects (percentage points) | Difference in relative efficiency gains (percentage points) |',
              '|---|---:|---:|']
    for arm,metrics in result['contrasts'].items():
        lines.append(f'| {LABEL[arm]} | {interval(metrics["accuracy"]["busier_minus_quieter"],100,1)} | '
                     f'{interval(metrics["relative_efficiency"]["busier_minus_quieter"],100,1)} |')
    lines += ['', 'Positive values indicate a larger improvement over standard in the busier half. '
              'The 95% intervals resample questions within panels and keep repeats together. The groups describe recent scheduled arrivals. '
              'A controller that switches budgets would need a live test to measure its effect on subsequent requests.', '',
              '[Secondary design](load-strata-design.md) · [Estimates and intervals](load-strata.json) · [Arrival assignments](load-strata-offers.csv) · [Main experiment](README.md)']
    (out/'LOAD-STRATA.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    analyze(read(parser.parse_args().study))
