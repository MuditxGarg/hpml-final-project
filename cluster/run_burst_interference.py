"""Submit the paired study, run the registered branch, and publish audited results."""
import argparse
from collections import Counter
import fcntl
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

from burst_interference import frozen, require
from controller_report import save_csv
from controller_study import read, sha, write
from report_burst_interference import audit_stage
from report_capacity_confirmation import read_csv, write_gzip
from run_burst_margin import check_suite, job_states


def starts(spec,name):
    return sum(2 if arm=='replicas2' else 1 for arm in spec['groups'][name]['arms'])


def batch(root,key,options):
    log=root/'logs'/(key+'-%j')
    cmd=['sbatch','--parsable','--no-requeue','--account=edu','--job-name=hpml-bi-'+key,
         '--output='+str(log)+'.out','--error='+str(log)+'.err',*options]
    job=subprocess.check_output(cmd,text=True).strip().split(';')[0]
    require(job.isdigit(),'Unexpected sbatch receipt')
    print(f'Submitted {key} as {job}',flush=True)
    return dict(job=job,command=cmd)


def dependency(ids,how):
    if not ids:
        return []
    states=job_states(ids)
    keep=[j for j in ids if states.get(j,{}).get('state')!='COMPLETED']
    return ['--dependency='+how+':'+':'.join(keep)] if keep else []


def runner(study,script,arg,python):
    root=Path(study['root'])
    env=['env','PYTHONDONTWRITEBYTECODE=1','OMP_NUM_THREADS=4','OPENBLAS_NUM_THREADS=2',
         'MKL_NUM_THREADS=2','PYTHONPATH='+str(root/'code')+':'+str(root/'inputs/source')]
    return '--wrap='+shlex.join(env+[str(python),'-B','-u',str(root/'code'/script),str(root/'study.json'),arg])


def audit_runner(study, stage):
    script = study.get('audit_script', 'run_burst_interference.py')
    python = study.get('cpu_python') or Path(study['repo'])/'.venv/bin/python'
    return runner(study, script, stage, python)


def submit(study,spec,stage,windows):
    root=Path(study['root'])
    names=sorted((n for n,g in spec['groups'].items() if g['stage']==stage and g['window'] in windows),
                 key=lambda n:(spec['groups'][n]['repetition'],spec['groups'][n]['window']))
    require(names,'Unknown stage or empty selection')
    with (root/'submission.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ledger=read(root/'jobs.json') if (root/'jobs.json').exists() else {}
        used=sum(v.get('starts',0)+v.get('earlier_starts',0) for v in ledger.values())
        remaining=spec['start_limit']-used
        if stage!='primary' and sum(starts(spec,n) for n in names if n not in ledger)>remaining:
            # A failed allocation may consume part of the follow-up budget. Retain whole pairs.
            bundles=([names] if stage=='capacity' else
                     [[n for n in names if spec['groups'][n]['window']==w] for w in sorted(windows,reverse=True)])
            accepted=[]
            for group in bundles:
                cost=sum(starts(spec,n) for n in group if n not in ledger)
                if cost<=remaining:
                    accepted.extend(group)
                    remaining-=cost
            names=accepted
        require(used+sum(starts(spec,n) for n in names if n not in ledger)<=spec['start_limit'],'GPU start budget exceeded')
        if not names:
            write(root/'budget-limit.json',dict(stage=stage,reason='No complete paired allocation fits',used=used))
            return False
        path=root/(stage+'-groups.json')
        require(not path.exists() or read(path)==names,'Stage selection changed')
        write(path,names)
        checks=[read(root/'cpu-job.json')['job']] if stage=='primary' else []
        pending=dependency(checks,'afterok')
        for pos,name in enumerate(names):
            if name in ledger:
                continue
            g=spec['groups'][name]
            slot=pos+pos//2 if len(names)==4 else pos
            part,qos=('short','free') if slot%2==0 else ('burst','burst')
            options=['--partition='+part,'--qos='+qos,'--gres=gpu:l40s:'+str(g['gpus']),
                 '--cpus-per-task='+str(8*g['gpus']),'--mem='+str(11*g['gpus'])+'G',
                 '--time='+('01:10:00' if len(g['arms'])==3 else '00:55:00'),*pending,
                 runner(study,'serve_burst_interference.py',name,Path(study['assets'])/'gpu-env/bin/python')]
            ledger[name]=dict(batch(root,name,options),kind='gpu',stage=stage,starts=starts(spec,name))
            write(root/'jobs.json',ledger)
        gate='audit-'+stage
        if gate not in ledger:
            options=['--partition=edu1,short','--qos=free','--cpus-per-task=2','--mem=7G','--time=00:25:00',
                     *dependency([ledger[n]['job'] for n in names],'afterany'),
                     audit_runner(study,stage)]
            ledger[gate]=dict(batch(root,gate,options),kind='audit',stage=stage)
            write(root/'jobs.json',ledger)
    return True


def recover(study,spec,stage,names):
    root=Path(study['root'])
    with (root/'submission.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ledger=read(root/'jobs.json')
        ids=[ledger[n]['job'] for n in names]
        states=job_states(ids)
        for delay in (2,4,8):
            if all(states.get(j,{}).get('state') not in (None,'PENDING','RUNNING','COMPLETING') for j in ids):
                break
            time.sleep(delay)
            states=job_states(ids)
        failed=[n for n in names if states.get(ledger[n]['job'],{}).get('state')!='COMPLETED' or
                states[ledger[n]['job']]['exit_code']!='0:0']
        if not failed:
            return False
        write(root/(stage+'-incomplete-'+os.environ.get('SLURM_JOB_ID','local')+'.json'),states)
        for n in failed:
            entry=ledger[n]
            job=entry['job']
            reason=states.get(job,{}).get('state','unknown')
            count=len(list((root/'runs'/n/('job-'+job)).glob('*/start-*.json')))
            require(not entry.get('previous_attempts') and reason in ('TIMEOUT','NODE_FAIL','PREEMPTED','BOOT_FAIL') and
                    sum(v.get('starts',0)+v.get('earlier_starts',0) for v in ledger.values())+count<=spec['start_limit'],
                    f'{n} requires review after {reason}')
            args=[x for x in entry['command'][2:] if not x.startswith(('--job-name','--output','--error','--dependency','--no-requeue','--account'))]
            if reason=='TIMEOUT':
                args=['--time=01:30:00' if x.startswith('--time=') else x for x in args]
            ledger[n]=dict(entry,**batch(root,n+'-retry',args),earlier_starts=count,previous_attempts=[dict(entry,state=reason)])
            write(root/'jobs.json',ledger)
        gate='audit-'+stage
        old=ledger[gate]
        options=['--partition=edu1,short','--qos=free','--cpus-per-task=2','--mem=7G','--time=00:25:00',
                 *dependency([ledger[n]['job'] for n in failed],'afterany'),
                 audit_runner(study,stage)]
        ledger[gate]=dict(batch(root,gate+'-retry',options),kind='audit',stage=stage,previous_attempts=[old])
        write(root/'jobs.json',ledger)
        return True


def number(x, digits=2):
    return '∞' if x is None else f'{x:.{digits}f}'


def table(decisions):
    lines=['| Stage | Condition | Intervals passed | Worst p95 (s) | Timely background | Timely correct MATH | Eventual correct MATH | Timely deliveries/s | Timely deliveries/active GPU-hour |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for d in decisions:
        for c in d['conditions']:
            math=f"{c['timely_math']}/{c['math']}" if c['math'] else '—'
            correct=f"{c['correct_math']}/{c['math']}" if c['math'] else '—'
            lines.append(f"| {d['stage']} | {c['arm']} | {c['passed']}/{c['intervals']} | {number(c['worst_s'])} | "
                         f"{c['timely_background']}/{c['background']} | {math} | {correct} | {c['goodput']:.3f} | {c['deliveries_per_gpu_hour']:,.0f} |")
    return lines


def primary_note(study,decision):
    dest=Path(study['output'])
    lines=['# Paired interference screening','',*table([decision]),'',
           f"The registered rule selected **{decision['next_stage']}** for {', '.join(decision['next_windows'])}.",
           '', '[Design](design.md) · [Primary decision and paired target quality](primary-decision.json) · [Archived burst timeline](burst-timeline.png)']
    write(dest/'primary-decision.json',decision)
    (dest/'primary.md').write_text('\n'.join(lines)+'\n')


def publish(study,spec):
    root,dest=Path(study['root']),Path(study['output'])
    primary=read(root/'stages/primary/decision.json')
    stage=primary['next_stage']
    stages=['primary',stage]
    ds=[read(root/'stages'/s/'decision.json') for s in stages]
    require(all(d['protocol_sha256']==sha(root/'protocol.json') for d in ds),'Stage seal changed')
    full=len(ds[-1]['groups'])==sum(g['stage']==stage and g['window'] in primary['next_windows'] for g in spec['groups'].values())
    ledger=read(root/'jobs.json')
    attempted=sum(v.get('starts',0)+v.get('earlier_starts',0) for v in ledger.values())
    require(attempted<=spec['start_limit'],'Too many GPU starts')
    last={c['arm']:c for c in ds[-1]['conditions']}
    if stage=='capacity':
        dual=last['replicas2']
        if full and dual['passed']==dual['intervals']:
            verdict='Two L40S replicas met the background deadline in both replays of excerpt 4 at the original mixed demand.'
        else:
            verdict=f"Two L40S replicas met the deadline in {dual['passed']}/{dual['intervals']} tested intervals on excerpt 4."
        control=last['mixed2048']
        detail=f"One replica passed {control['passed']}/{control['intervals']}. Duplicating the model changed timely deliveries per active GPU-hour by {100*(dual['deliveries_per_gpu_hour']/control['deliveries_per_gpu_hour']-1):+.1f}%."
    elif stage=='confirmation':
        c=last['mixed1536']; q=ds[-1]['quality'][0]
        clears=full and c['passed']==c['intervals'] and all(q[k]['ci95'][0]>=spec['quality_margin'] for k in ('timely','correct'))
        verdict='The fixed 1,536-token cap cleared the held-out latency and MATH quality criteria.' if clears else 'The fixed 1,536-token cap fell short of complete held-out confirmation.'
        detail=f"The 1,536 cap passed {c['passed']}/{c['intervals']} held-out intervals."
    elif stage=='deferral':
        a,b=last['queue-delay'],last['blind-delay']
        verdict=f"Queue-triggered deferral passed {a['passed']}/{a['intervals']} intervals and load-blind deferral passed {b['passed']}/{b['intervals']}."
        detail=f"Queue-based assignment changed timely deliveries/s by {100*(a['goodput']/b['goodput']-1):+.1f}% compared with the matched blind assignment."
    else:
        verdict='Disagreement across primary repetitions triggered a further matched repeat.'
        detail='The per-interval table identifies the conditions and arrival cohorts whose decisions changed across fresh starts.'
    out=root/'verified-results';out.mkdir(exist_ok=True)
    for file in ('cells.csv','intervals.csv','grades.csv.gz','timings.csv.gz'):
        rows=[dict(stage=s,**r) for s in stages for r in read_csv(root/'stages'/s/file)]
        (write_gzip if file.endswith('gz') else save_csv)(out/file,rows)
    decision=dict(verdict=verdict,detail=detail,full_followup=full,protocol_sha256=sha(root/'protocol.json'),stages=ds,
              measured_offer_count=sum(d['measured_offers'] for d in ds),audited_starts=sum(d['starts'] for d in ds),
              attempted_starts=attempted,tests=check_suite(root))
    write(out/'decision.json',decision)
    write(out/'verification.json',{s:read(root/'stages'/s/'verification.json') for s in stages})
    lines=['# Burst interference and serving capacity','',verdict+' '+detail,'',*table(ds),'',
           'The reference peak is 5.00 background-equivalent requests/s. The 24.75 s deadline is measured from original offer to completion. The background-only condition preserves each original background request.',
           '', '## Paired MATH quality','',
           '| Stage | Comparison | Timely accuracy difference, pp (95% CI) | Eventual accuracy difference, pp (95% CI) |','|---|---|---:|---:|']
    for d in ds:
        for q in d['quality']:
            def fmt(k):
                v=q[k];l,h=v['ci95']
                return f"{v['difference']*100:+.2f} ({l*100:+.2f}, {h*100:+.2f})"
            lines.append(f"| {d['stage']} | {q['candidate']} vs {q['reference']} | {fmt('timely')} | {fmt('correct')} |")
    lines+=['',f"The audit covers {decision['audited_starts']} server starts, {decision['measured_offer_count']:,} measured offers, and {decision['tests']} passing CPU tests. Slurm allocated {sum(d['allocated_gpu_hours'] for d in ds):.2f} GPU-hours to the completed groups, including model startup and any reserved idle GPU.",
            '', '![Archived 5.00 burst arrivals, completions, and engine queue](burst-timeline.png)','',
            'The shaded window marks the busiest ten seconds of each excerpt. The dashed line marks the start of interval 10 on excerpt 4. Counts are binned every two seconds. Request queue latency is grouped by original offer time. Server occupancy uses the maximum sampled value in each bin.',
            '', '[Design](design.md) · [Per-run results](cells.csv) · [Interval timings](intervals.csv) · [Decisions](decision.json) · [Slurm jobs](jobs.json)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    shutil.copyfile(root/'jobs.json',out/'jobs.json')
    shutil.copyfile(root/'cpu-tests.xml',out/'cpu-tests.xml')
    for file in sorted(out.iterdir(),key=lambda p:p.name=='README.md'):
        tmp=dest/(file.name+'.part');shutil.copyfile(file,tmp);tmp.replace(dest/file.name)


def main(study,action):
    root,spec=frozen(study)
    if action=='start':
        submit(study,spec,'primary',['old-3','old-4'])
        return
    check_suite(root)
    names=read(root/(action+'-groups.json'))
    if recover(study,spec,action,names):
        return
    decision=audit_stage(study,spec,action,names,read(root/'jobs.json'))
    if action=='primary':
        primary_note(study,decision)
        submit(study,spec,decision['next_stage'],decision['next_windows'])
    else:
        publish(study,spec)
    print(decision,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('action',choices=('start','primary','capacity','deferral','confirmation','repeat'))
    args=parser.parse_args()
    main(read(args.study),args.action)
