"""Audit fixed budgets and quota-matched live routing under a qualified queue waveform."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

from controller_report import save_csv
from controller_study import read, write, sha, verify_bundle
from pressure_workload import queue_evidence, qualifies
from report_cap_ablation import collect, comparisons, condition, finite_interval, interval, json_rows
from report_midpoint import validate_allocation

STD, CAP, QUEUE, BLIND = '1:0','midpoint-cap','queue-midpoint','blind-midpoint'
CONTROL='0:0'
LIMIT='1:0+cap@1536'
ARMS=(STD,CAP,QUEUE,BLIND)
ACTIONS={STD:STD, CAP:LIMIT, QUEUE:(STD,LIMIT), BLIND:(STD,LIMIT)}
PAIRS=((1,0),(2,3),(2,0),(2,1),(3,0))
LABEL={STD:'Standard 2,048', CAP:'Fixed 1,536', QUEUE:'Queue-aware', BLIND:'Load-blind', CONTROL:'Background only'}


def audit_assignment(rows, seed, arm, limit):
    targets=[r for r in rows if r['stream']=='target' and r['measured']]
    ranked=sorted((r['question_id'] for r in targets),
                  key=lambda q:hashlib.sha256(f'{arm}:{seed}:{q}'.encode()).digest())
    blind=set(ranked[:limit])
    assigned=[r for r in targets if r.get('policy_decision_index') is not None]
    assigned.sort(key=lambda r:r['policy_decision_index'])
    used=0
    outcomes=[]
    for index,r in enumerate(assigned):
        if index!=r['policy_decision_index']:
            raise ValueError('Missing or duplicate quota decision index')
        q=r['question_id']
        signal=r.get('policy_signal')
        fresh=signal is not None and signal['age_s']<=5
        waiting=signal['waiting'] if fresh else None
        reason=r['policy_reason']
        if arm==BLIND:
            limited=q in blind
            expected_reason='seeded assignment'
        else:
            limited=not fresh or waiting>0
            expected_reason='no fresh signal' if not fresh else ('queue occupied' if limited else 'queue empty')
            needed=limit-used
            if limited and needed==0:
                limited,expected_reason=False,'quota override to standard'
            elif not limited and needed==len(targets)-index:
                limited,expected_reason=True,'quota override to limited'
        if bool(r.get('shallow_cap'))!=limited or reason!=expected_reason or r.get('shallow_cap') not in (None,1536):
            raise ValueError('Recorded quota choice differs from the independently replayed rule')
        used+=int(limited)
        outcomes.append(dict(seed=seed,arm=arm,question=q,phase=r['phase'],decision=index,limited=limited,
                             signal_fresh=fresh,waiting=waiting,reason=reason,overridden=reason.startswith('quota override')))
    if len(assigned)==len(targets) and used!=limit:
        raise ValueError('Completed cell has the wrong number of cap assignments')
    return outcomes


def audit_controls(root, bundle, collected):
    queue_phases,decisions,series=[],[],[]
    specs=read(bundle/'policies.json')
    limits={s['name']:s['limited_count'] for s in specs if s['kind']=='quota'}
    for seed in collected['seeds']:
        run=root/f'attempt-1/runs/seed-{seed}/seed-{seed}-recorded'
        trace=read(run/'trace.json')
        for cell in read(run/'cells.json'):
            arm=condition(cell)
            telemetry=json_rows(run/(cell['cell']+'-server.jsonl'))
            for v in queue_evidence(telemetry,trace['schedule']):
                queue_phases.append(dict(seed=seed,arm=arm,**v))
            from pressure_workload import WAITING
            for q in telemetry:
                m=q.get('metrics',{})
                if WAITING in m:
                    series.append(dict(seed=seed,arm=arm,at_s=q['at_s']-trace['warmup_s'],waiting=m[WAITING]))
            if arm in limits:
                decisions.extend(audit_assignment(json_rows(run/(cell['cell']+'.jsonl')),seed,arm,limits[arm]))
    return queue_phases,decisions,series


def goodput_contrasts(cells, seed):
    blocks=sorted({c['seed'] for c in cells})
    paired={(c['seed'],c['arm']):c for c in cells}
    data=np.array([[[paired[b,a]['timely_bg']+paired[b,a]['timely_target'],paired[b,a]['wall_s']]
                    for a in ARMS] for b in blocks])
    rng=np.random.default_rng(seed)
    weights=rng.multinomial(len(blocks),[1/len(blocks)]*len(blocks),size=10_000)
    sampled=(weights @ data.reshape(len(blocks),-1)).reshape(-1,len(ARMS),2)
    def ratio(values,i,j):
        rates=values[...,0]/values[...,1]
        return rates[...,i]/rates[...,j]-1
    out={}
    for a,b in PAIRS:
        out[ARMS[a]+' minus '+ARMS[b]]=dict(**finite_interval(ratio(data.sum(axis=0),a,b),ratio(sampled,a,b)),
                    by_block=[dict(seed=block,change=float(ratio(d,a,b))) for block,d in zip(blocks,data)])
    return out


def mean_wait_fraction(phases, pressure):
    values=[v['waiting_fraction'] for v in phases if v['pressure']==pressure and v['waiting_fraction'] is not None]
    return sum(values)/len(values) if values else None


def summarize(protocol,collected,phases,decisions):
    records,cells,bg=collected['targets'],collected['cells'],collected['phases']
    seeds=collected['seeds']
    result=dict(status='complete' if seeds==protocol['serving_seeds'] else 'partial',seeds=seeds,cells=len(cells),
                questions=len({r['question'] for r in records}),target_offers=len(records),background_checks=len(bg),
                background_violations=sum(not v['meets_loose'] for v in bg),power_warnings=collected['warnings'])
    if not records:return result
    if len(records)!=len(seeds)*protocol['questions_per_block']*len(ARMS) or any(n!=1 for n in Counter((r['question'],r['arm']) for r in records).values()):
        raise ValueError('Unbalanced or repeated question in independent panels')
    arms={}
    for arm in (*ARMS,CONTROL):
        jobs=[v for v in records if v['arm']==arm]
        cond=[v for v in cells if v['arm']==arm]
        tails=[v for v in bg if v['arm']==arm]
        wait=[v for v in phases if v['arm']==arm]
        positives={v['seed'] for v in wait if v['pressure'] and v['sustained']}
        robust={s for s in positives if all(v['coverage'] for v in wait if v['seed']==s)}
        cost=sum(v['gpu_s'] for v in jobs)
        timely=sum(v['timely'] for v in jobs)
        chosen=[v for v in decisions if v['arm']==arm]
        arms[arm]=dict(jobs=len(jobs),timely=timely,tight=sum(v['timely_tight'] for v in jobs),eventual=sum(v['correct'] for v in jobs),
            tokens=sum(v['tokens'] for v in jobs),gpu_s=cost,efficiency=timely/cost if cost else None,statuses=dict(Counter(v['status'] for v in jobs)),
            goodput=sum(v['timely_bg']+v['timely_target'] for v in cond)/sum(v['wall_s'] for v in cond),
            background_on_time=sum(v['timely_bg'] for v in cond),background_offers=sum(v['jobs'] for v in tails),
            background_failures=sum(v['failures'] for v in tails),background_violations=sum(not v['meets_loose'] for v in tails),
            max_background_p95_s=max((v['unconditional_p95_s'] for v in tails if v['unconditional_p95_s'] is not None),default=None),
            sustained_blocks=len(robust),pressure_windows=sum(v['pressure'] and v['sustained'] for v in wait),
            pressure_wait_fraction=mean_wait_fraction(wait,True),recovery_wait_fraction=mean_wait_fraction(wait,False),
            max_waiting=max((v['max_waiting'] for v in wait if v['max_waiting'] is not None),default=None),
            preemptions=sum(v['preemptions'] for v in cond),decisions=len(chosen),capped=sum(v['limited'] for v in chosen),
            overrides=sum(v['overridden'] for v in chosen),stale=sum(not v['signal_fresh'] for v in chosen),
            capped_with_wait=sum(v['limited'] and (v['waiting'] or 0)>0 for v in chosen),decision_reasons=dict(Counter(v['reason'] for v in chosen)))
    effects=comparisons(records,protocol,arms=ARMS,pairs=PAIRS)
    primary=effects[CAP+' minus '+STD]
    def lower(k):
        bounds=primary[k]['ci95']
        return bounds[0] if bounds else -math.inf
    minimum=math.ceil(.8*len(protocol['serving_seeds']))
    checks=dict(complete=result['status']=='complete',sustained_queue=min(arms[STD]['sustained_blocks'],arms[CONTROL]['sustained_blocks'])>=minimum,
                efficiency=lower('relative_efficiency_gain')>protocol['relative_efficiency_margin'],
                quality=lower('timely_quality_gap')>=protocol['timely_quality_margin']-1e-12,
                background=arms[CAP]['background_violations']==0,power=not result['power_warnings'])
    result.update(arms=arms,effects=effects,whole_cell_changes=goodput_contrasts(cells,protocol['analysis_seed']+1),
                  primary_checks=checks,qualifies=all(checks.values()))
    return result


def validate_pilots(root, layout_dir, qualification):
    for trial in qualification['attempts']:
        for pilot in trial['pilots']:
            base=root/'attempt-1/pressure-qualification'
            tag=trial['layout'].removesuffix('.json')+'-'+str(pilot['seed'])
            trace=read(base/(tag+'-trace.json'))
            if sha(base/(tag+'-trace.json'))!=pilot['trace_sha256']:raise ValueError('Pressure trace checksum mismatch')
            jobs=json_rows(base/(tag+'-jobs.jsonl'))
            if any(r['status']!='not_offered_control' for r in jobs if r['stream']=='target'):
                raise ValueError('Target offered during pressure qualification')
            bg=[r for r in jobs if r['measured'] and r['stream']=='background']
            phases=queue_evidence(json_rows(base/(tag+'-metrics.jsonl')),trace['schedule'],'gauges')
            if phases!=pilot['phases'] or qualifies(phases,bg)!=pilot['passed']:
                raise ValueError('Independent pressure qualification differs')
    if qualification.get('chosen') and sha(layout_dir/qualification['chosen'])!=qualification['layout_sha256']:
        raise ValueError('Qualified layout hash mismatch')


def report(study):
    root,bundle,out=(Path(study[k]) for k in ('root','bundle','curated_output'))
    verify_bundle(bundle)
    protocol=read(bundle/'protocol.json')
    accounting=validate_allocation(root,out)
    for raw,dest in [('execution.json','execution.json'),('hardware.json','hardware.json'),('calibration/calibration.json','calibration.json'),
                     ('pressure-qualification/qualification.json','qualification.json')]:
        f=root/'attempt-1'/raw
        if f.exists():shutil.copyfile(f,out/dest)
    execution=read(out/'execution.json') if (out/'execution.json').exists() else {}
    qualification=read(out/'qualification.json') if (out/'qualification.json').exists() else {}
    layout_dir=(root/'attempt-1/pressure-qualification/layouts') if 'target_reference_ceiling' in protocol else bundle
    if qualification:validate_pilots(root,layout_dir,qualification)
    if not qualification.get('chosen'):
        result=dict(status=execution.get('status',accounting['State']),seeds=[],questions=0,target_offers=0,cells=0,background_checks=0)
    else:
        selected=layout_dir/qualification['chosen']
        collected=collect(root,bundle,actions=ACTIONS,layout_path=selected)
        queue,decisions,series=audit_controls(root,bundle,collected)
        result=summarize(protocol,collected,queue,decisions)
        shutil.copyfile(selected,out/'selected-arrivals.json')
        for name,data in [('targets',collected['targets']),('cells',collected['cells']),('background-by-quarter',collected['phases']),
                          ('queue-by-quarter',queue),('decisions',decisions),('queue-telemetry',series)]:
            save_csv(out/(name+'.csv'),data)
        if collected['seeds']:
            scores=[root/f'attempt-1/runs/seed-{s}/scored.jsonl' for s in collected['seeds']]
            with (out/'scored.jsonl').open('wb') as f:
                for src in scores:f.write(src.read_bytes())
            write(out/'sources.json',dict(raw_root=str(root),report_sha256=sha(Path(__file__)),layout_sha256=sha(selected),
                  score_file_hashes={str(f.relative_to(root)):sha(f) for f in scores}))
    result.update(gpu_job=accounting['JobID'],gpu_seconds=int(accounting['ElapsedRaw']),scheduler_state=accounting['State'],
                  bundle_sha256=sha(bundle/'SHA256.json'),pressure_multiplier=qualification.get('high_multiplier'))
    write(out/'result.json',result)
    if result.get('arms'):
        subplot=Path(__file__).resolve()
        subprocess.run([str(Path(study['repo'])/'.venv/bin/python'),'-B',str(subplot),'plot',str(out)],check=True)
    write_report(out,result)
    print(result['status'],result['target_offers'],result.get('primary_checks',{}))


def write_report(out,r):
    lines=['# Serving budgets and queue-aware routing under sustained congestion','',
           f'{len(r["seeds"])} complete blocks produced {r["target_offers"]:,} target offers on {r["questions"]} distinct questions '
           f'in {r["cells"]} matched cells. The GPU allocation lasted {r["gpu_seconds"]/3600:.2f} hours.', '']
    if r.get('arms'):
        a=r['arms'];n=len(r['seeds'])
        for arm in ARMS:
            assert a[arm]['jobs']==r['questions']
        selected='qualified' if r['qualifies'] else 'missed the requirements for changing the default'
        lines += [f'The fixed 1,536-token cap {selected}. '
                  f'Its background p95 exceeded the deadline in {a[CAP]["background_violations"]}/{4*n} quarters. '
                  f'The control and standard met the sustained queue criterion in {a[CONTROL]["sustained_blocks"]}/{n} and {a[STD]["sustained_blocks"]}/{n} blocks.', '',
                  '| Strategy | Correct by loose deadline | Correct by tight deadline | Eventual correct | Target tokens | Timely / attributed GPU-s | Whole-server goodput / s | Background p95 misses |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|']
        for arm in (*ARMS,CONTROL):
            v=a[arm]
            counts=[f'{v[k]}/{v["jobs"]}' if v['jobs'] else '—' for k in ('timely','tight','eventual')]
            eff=f'{v["efficiency"]:.3f}' if v['efficiency'] is not None else '—'
            lines.append(f'| {LABEL[arm]} | '+' | '.join(counts)+f' | {v["tokens"]:,} | {eff} | {v["goodput"]:.3f} | {v["background_violations"]}/{4*n} |')
        lines+=['','| Comparison | Relative target efficiency change (%) | Timely accuracy change (points) | Whole-server goodput change (%) |',
                '|---|---:|---:|---:|']
        for k,e in r['effects'].items():
            aa,bb=k.split(' minus ')
            lines.append(f'| {LABEL[aa]} minus {LABEL[bb]} | {interval(e["relative_efficiency_gain"],100,1)} | '
                         f'{interval(e["timely_quality_gap"],100,1)} | {interval(r["whole_cell_changes"][k],100,1)} |')
        cal=read(out/'calibration.json')
        v=a[QUEUE]; blind=a[BLIND]
        lines+=['',f'The primary decision requires a lower efficiency bound above +5%, a lower timely-accuracy bound of at least −5 points, '
                f'every candidate background interval on time, clean power comparisons and verified congestion across all planned blocks. '
                'Target effects use 10,000 paired question resamples within panels. Whole-server intervals resample matched traffic blocks.', '',
                f'Fresh calibration selected {cal["light_rate_rps"]:g} and {cal["contended_rate_rps"]:g} requests/s. '
                f'The nominal pressure and recovery rates were {r["pressure_multiplier"]*cal["contended_rate_rps"]:.2f} and '
                f'{.5*cal["contended_rate_rps"]:.2f} background requests/s. Each quarter rounds to a whole number of offers. '
                f'The tight and loose deadlines were {cal["latency_targets_s"][0]:.2f} and {cal["latency_targets_s"][-1]:.2f} seconds. '
                f'Across conditions, {r["background_violations"]}/{r["background_checks"]} failure-aware background p95 checks missed the loose deadline. '
                f'The power audit produced {len(r["power_warnings"])} warnings.', '',
                f'The queue-aware and blind strategies capped {v["capped"]}/{v["jobs"]} and {blind["capped"]}/{blind["jobs"]} targets. '
                f'Queue feedback assigned the shorter budget with a positive waiting gauge {v["capped_with_wait"]} times, versus {blind["capped_with_wait"]} for random assignment. '
                f'The quota overrode feedback on {v["overrides"]} decisions. {v["stale"]} queue-aware choices had stale or missing telemetry.', '',
                '![Queue depth during the pressure and recovery cycles](queue-traces.png)', '',
                'The independent questions come from the original MATH test set in the PRM800K development split. All MATH-500 IDs and normalized duplicates were excluded. '
                'Traffic and background token lengths are controlled experimental inputs. Target GPU time is allocated by output-token share. '
                'Whole-server goodput counts timely correct targets plus timely background deliveries per measured cell wall-second, including warm-up and drain. '
                '[PRM800K](https://github.com/openai/prm800k) · [MATH benchmark](https://github.com/hendrycks/math)','',
                '[Targets](targets.csv) · [Cells](cells.csv) · [Quota decisions](decisions.csv) · [Background p95](background-by-quarter.csv) · '
                '[Queue measurements](queue-by-quarter.csv) · [Frozen selected workload](selected-arrivals.json)','']
    else:
        lines+=['The allocation ended before any complete matched target block could be scored. The execution and pressure-qualification files record the reason.','']
    lines+=['[Frozen design](design.md) · [Numerical results](result.json) · [Slurm accounting](slurm-accounting.txt)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')


def plot(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    r=read(out/'result.json')
    with (out/'queue-telemetry.csv').open() as f:rows=list(csv.DictReader(f))
    with (out/'cells.csv').open() as f:cells=list(csv.DictReader(f))
    window=float(cells[0]['window_s'])
    fig,axes=plt.subplots(2,1,figsize=(8,5),sharex=True,layout='constrained')
    for ax,arms,title in zip(axes,[(CONTROL,STD,CAP),(QUEUE,BLIND)],['Fixed budgets and background control','Equal-share routing']):
        for j in (0,2):
            ax.axvspan(j*window/4,(j+1)*window/4,color='#f3e4da',zorder=0)
        grid=np.arange(0,window,1.)
        for arm in arms:
            curves=[]
            for seed in r['seeds']:
                points=[(float(v['at_s']),float(v['waiting'])) for v in rows if int(v['seed'])==seed and v['arm']==arm]
                if points:
                    t,w=zip(*points)
                    curves.append(np.interp(grid,t,w,left=np.nan,right=np.nan))
            if curves:ax.plot(grid,np.nanmedian(curves,axis=0),label=LABEL[arm],lw=1.6)
        ax.set(title=title,ylabel='Waiting requests')
        ax.spines[['right','top']].set_visible(False)
        ax.legend(frameon=False,fontsize=8,ncol=len(arms),loc='upper left')
    axes[-1].set_xlabel('Seconds after warm-up')
    fig.suptitle('Median waiting queue across matched blocks')
    fig.supxlabel('Shading marks scheduled pressure. Unshaded intervals are recovery.',fontsize=9)
    for ext in ('png','pdf'):fig.savefig(out/('queue-traces.'+ext),dpi=170)
    plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['report','plot'])
    p.add_argument('path',type=Path)
    a=p.parse_args()
    if a.command=='report':report(read(a.path))
    else:plot(a.path)
