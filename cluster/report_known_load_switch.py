"""CPU report for the prespecified known-load study; incomplete panels stay separate."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

CONDITIONS=['control','fixed-direct','fixed-reasoning','known-load','matched-random']

def score(rows,gold,elapsed,verify):
    target=[];bg_timely=0;tokens=0
    for r in rows:
        if not r.get('measured'):continue
        tokens+=r.get('completion_tokens') or 0
        if r['stream']=='background':
            bg_timely+=int(r['status']=='completed' and r.get('latency_s',math.inf)<=30)
        elif r['status']!='not_offered_control':
            ok=r['status']=='completed' and r.get('pred') is not None and bool(verify(gold[r['question_id']],r['pred']))
            target.append(dict(question=r['question_id'],phase=r.get('phase'),phase_rate=r.get('phase_rate'),
                correct=ok,correct_87s=ok and r.get('latency_s',math.inf)<=87,
                correct_30s=ok and r.get('latency_s',math.inf)<=30,status=r['status'],latency_s=r.get('latency_s'),
                assigned_budget=r.get('assigned_budget'),tokens=r.get('completion_tokens',0)))
    result=dict(target_offers=len(target),correct=sum(r['correct'] for r in target),
                correct_87s=sum(r['correct_87s'] for r in target),correct_30s=sum(r['correct_30s'] for r in target),
                background_timely=bg_timely,output_tokens=tokens,cell_elapsed_s=elapsed)
    result['timely_deliveries_per_cell_s']=(result['correct_87s']+bg_timely)/elapsed
    return target,result

def csvwrite(path,rows):
    if not rows:return
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main(a):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tcr_pipeline_full/tcr_pipeline'))
    import math_verify
    from answer_scoring import is_correct
    from known_load_switch import background_summary
    gold=json.loads(a.gold.read_text());a.out.mkdir(parents=True,exist_ok=False)
    totals=[];answers=[];deltas=[];phase_rows=[];partial=[]
    for folder in sorted(a.run.glob('panel-*')):
        if not all((folder/(c+'-rows.json')).exists() and (folder/(c+'-summary.json')).exists() for c in CONDITIONS):
            partial.append(folder.name);continue
        if not all((folder/(c+'-telemetry.json')).exists() for c in CONDITIONS):raise ValueError('Missing telemetry')
        entries={}
        for condition in CONDITIONS:
            rows=json.loads((folder/(condition+'-rows.json')).read_text())
            elapsed=json.loads((folder/(condition+'-summary.json')).read_text())['elapsed_s']
            target,metrics=score(rows,gold,elapsed,is_correct)
            if condition!='control' and len(target)!=60:raise ValueError('Incomplete target cohort')
            bg=background_summary(rows)
            telemetry=json.loads((folder/(condition+'-telemetry.json')).read_text())
            samples=[r for r in telemetry if 20<=r['at_s']<220]
            waits=[r['gauges']['vllm:num_requests_waiting'] for r in samples if 'vllm:num_requests_waiting' in r.get('gauges',{})]
            entry=dict(panel=folder.name,condition=condition,**metrics,background_passes=sum(p['passes'] for p in bg['phases'].values()),
                background_intervals=len(bg['phases']),background_feasible=len(bg['phases'])==4 and bg['all_pass'],
                waiting_samples=len(waits),waiting_positive_fraction=sum(w>0 for w in waits)/len(waits) if waits else None,
                waiting_max=max(waits) if waits else None)
            totals.append(entry);entries[condition]=(entry,target)
            answers.extend(dict(panel=folder.name,condition=condition,**r) for r in target)
            for phase in ('light','high'):
                subset=[r for r in target if r['phase_rate']==phase]
                if subset:phase_rows.append(dict(panel=folder.name,condition=condition,phase=phase,n=len(subset),
                    correct_87s=sum(r['correct_87s'] for r in subset),correct=sum(r['correct'] for r in subset)))
        for baseline in ('fixed-direct','fixed-reasoning','matched-random'):
            controller,ct=entries['known-load'];base,bt=entries[baseline]
            cm={r['question']:r for r in ct};bm={r['question']:r for r in bt}
            if cm.keys()!=bm.keys():raise ValueError('Unmatched question sets')
            deltas.append(dict(panel=folder.name,baseline=baseline,n=len(cm),
                timely_accuracy_delta_pp=100*(controller['correct_87s']-base['correct_87s'])/len(cm),
                gains=sum(cm[q]['correct_87s'] and not bm[q]['correct_87s'] for q in cm),
                losses=sum(bm[q]['correct_87s'] and not cm[q]['correct_87s'] for q in cm),
                delivery_rate_relative_delta=controller['timely_deliveries_per_cell_s']/base['timely_deliveries_per_cell_s']-1 if base['timely_deliveries_per_cell_s'] else None,
                both_background_feasible=controller['background_feasible'] and base['background_feasible']))
    csvwrite(a.out/'cells.csv',totals);csvwrite(a.out/'targets.csv',answers);csvwrite(a.out/'paired.csv',deltas);csvwrite(a.out/'phases.csv',phase_rows)
    status=dict(complete_panels=len(totals)//5,partial_panels=partial,question_intervals='Not substituted for independent server-run uncertainty',
                source_run=str(a.run.resolve()),primary_baseline='fixed-direct',target_deadline_s=87,background_deadline_s=30)
    (a.out/'status.json').write_text(json.dumps(status,indent=2)+'\n')
    lines=['# Known-load switching: measured results','',f'Complete paired panels: {status["complete_panels"]}. Partial panels excluded: {partial}.',
        '','These are realized online policies. The phase-aware policy is a prespecified schedule, not an optimal dynamic oracle.',
        'No equivalence or universal controller-failure claim follows from three panels. Background feasibility is required separately.',
        '','| Panel | Condition | Correct within 87 s | BG intervals passing | Timely deliveries / full cell s |',
        '|---|---|---:|---:|---:|']
    for r in totals:lines.append(f'| {r["panel"]} | {r["condition"]} | {r["correct_87s"]}/{r["target_offers"]} | {r["background_passes"]}/{r["background_intervals"]} | {r["timely_deliveries_per_cell_s"]:.4f} |')
    lines+=['','## Paired timely-answer differences','', '| Panel | Baseline | Difference (pp) | Gains / losses | Both BG feasible |','|---|---|---:|---:|---|']
    for r in deltas:lines.append(f'| {r["panel"]} | {r["baseline"]} | {r["timely_accuracy_delta_pp"]:+.2f} | {r["gains"]} / {r["losses"]} | {r["both_background_feasible"]} |')
    lines+=['','Full allocation GPU-time must be added from Slurm accounting. Output tokens are not GPU-time attribution. The background is synthetic; all target answers are real generations.']
    (a.out/'RESULTS.md').write_text('\n'.join(lines)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('run','gold','out'):p.add_argument('--'+key,type=Path,required=True)
    main(p.parse_args())
