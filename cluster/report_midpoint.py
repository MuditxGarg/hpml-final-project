"""Audit the live midpoint comparison and combine the three project-level selection decisions."""
import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import shutil
import subprocess

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from report_cap_ablation import ARMS, LABEL, collect, comparisons, interval


MIDPOINT = 'midpoint-cap'
MID_ACTIONS = {'1:0':'1:0', MIDPOINT:'1:0+cap@1536'}
NAMES = dict(LABEL, **{MIDPOINT:'Midpoint cap'})
PAIRS = ((1,0),)


def validate_allocation(root, out):
    job = read(root/'submission.json')['job_id']
    data = subprocess.check_output(['sacct','-X','-j',job,'-P','-o',
        'JobID,State,ExitCode,Start,End,ElapsedRaw,TimelimitRaw,AllocTRES%100,NodeList'],text=True)
    row, = [r for r in csv.DictReader(data.splitlines(),delimiter='|') if r['JobID']==job]
    if row['State'] in ('PENDING','RUNNING','COMPLETING','CONFIGURING'):
        raise ValueError(f'Allocation {job} is still active')
    (out/'slurm-accounting.txt').write_text(data)
    return row


def summarize(collected, protocol):
    records, cells, phases = (collected[k] for k in ('targets','cells','phases'))
    full = collected['seeds']==protocol['serving_seeds']
    result = dict(status='complete' if full else 'partial',seeds=collected['seeds'],questions=len({r['question'] for r in records}),
                  cells=len(cells),target_decisions=len(records),background_intervals=len(phases),
                  warnings=collected['warnings'])
    if not records:
        return result
    if full and (result['questions']!=protocol['questions'] or any(v!=2 for v in Counter((r['question'],r['arm']) for r in records).values())
                 or len(cells)!=3*len(collected['seeds']) or len(phases)!=len(cells)*protocol['measurement_phases']):
        raise ValueError('Invalid complete midpoint design')
    arms = {}
    for arm in MID_ACTIONS:
        these = [r for r in records if r['arm']==arm]
        measured = [c for c in cells if c['arm']==arm]
        cost = sum(r['gpu_s'] for r in these)
        timely = sum(r['timely'] for r in these)
        arms[arm] = dict(jobs=len(these),eventual_correct=sum(r['correct'] for r in these),timely=timely,
                         timely_tight=sum(r['timely_tight'] for r in these),tokens=sum(r['tokens'] for r in these),gpu_s=cost,
                         efficiency=timely/cost if cost else None, statuses=dict(Counter(r['status'] for r in these)),
                         whole_cell_goodput=sum(c['timely_bg']+c['timely_target'] for c in measured)/sum(c['wall_s'] for c in measured),
                         background_violations=sum(not p['meets_loose'] for p in phases if p['arm']==arm),
                         preemptions=sum(c['preemptions'] for c in measured))
    contrast = comparisons(records,protocol,arms=tuple(MID_ACTIONS),pairs=PAIRS,selection_alpha=protocol['selection_alpha'])
    result.update(arms=arms,comparisons=contrast,background_violations=sum(not p['meets_loose'] for p in phases))
    return result


def report(study):
    root,bundle,out = (Path(study[k]) for k in ('root','bundle','curated_output'))
    verify_bundle(bundle)
    protocol = read(bundle/'protocol.json')
    accounting = validate_allocation(root,out)
    collected = collect(root,bundle,actions=MID_ACTIONS)
    result = summarize(collected,protocol)
    result.update(gpu_job=accounting['JobID'],gpu_seconds=int(accounting['ElapsedRaw']),scheduler_state=accounting['State'],
                  bundle_sha256=sha(bundle/'SHA256.json'))
    write(out/'result.json',result)
    for name in ('execution.json','hardware.json','calibration/calibration.json'):
        f=root/'attempt-1'/name
        if f.is_file():
            shutil.copyfile(f,out/f.name)
    lines=['# Live midpoint comparison','',
           f'{len(result["seeds"])}/6 complete blocks produced {result["target_decisions"]} target offers on {result["questions"]} questions '
           f'in {result["cells"]} cells. The A6000 allocation lasted {result["gpu_seconds"]/3600:.2f} hours.','']
    if collected['targets']:
        for key,name in [('targets','target-stages.csv'),('cells','cells.csv'),('phases','background-by-interval.csv')]:
            save_csv(out/name,collected[key])
        streams = [root/f'attempt-1/runs/seed-{s}/scored.jsonl' for s in result['seeds']]
        with (out/'scored.jsonl').open('wb') as dest:
            for f in streams:
                dest.write(f.read_bytes())
        write(out/'sources.json',dict(raw_root=str(root),scored_sources={str(f.relative_to(root)):sha(f) for f in streams},
                                      bundle_sha256=result['bundle_sha256'],report_sha256=sha(Path(__file__))))
        lines += ['| Direct-answer budget | Correct by tight deadline | Correct by loose deadline | Eventual correct | Generated tokens | Timely / attributed GPU-s | Whole-cell goodput / s |',
                  '|---|---:|---:|---:|---:|---:|---:|']
        for arm,a in result['arms'].items():
            lines.append(f'| {NAMES[arm]} | {a["timely_tight"]}/{a["jobs"]} | {a["timely"]}/{a["jobs"]} | {a["eventual_correct"]} | '
                         f'{a["tokens"]:,} | {a["efficiency"]:.3f} | {a["whole_cell_goodput"]:.3f} |')
        sel = result['comparisons'][MIDPOINT+' minus 1:0']
        limit = read(out/'calibration.json')
        a,b = result['arms'][MIDPOINT],result['arms']['1:0']
        lines += ['', f'The midpoint changed timely target efficiency by {interval(sel["relative_efficiency_gain"],100,1)}% and '
                  f'timely accuracy by {interval(sel["timely_quality_gap"],100,1)} percentage points. Brackets give paired 95% intervals. '
                  f'It used {100*(1-a["tokens"]/b["tokens"]):.1f}% fewer generated tokens. Total-system goodput changed by '
                  f'{100*(a["whole_cell_goodput"]/b["whole_cell_goodput"]-1):+.1f}%.', '',
                  f'Fresh calibration selected {limit["light_rate_rps"]:g} and {limit["contended_rate_rps"]:g} requests/s. The tight and loose '
                  f'deadlines were {limit["latency_targets_s"][0]:.3f} and {limit["latency_targets_s"][-1]:.3f} seconds. '
                  f'{result["background_violations"]}/{result["background_intervals"]} background intervals missed the loose deadline. '
                  f'The midpoint missed {a["background_violations"]}. The control-relative power check produced {len(result["warnings"])} warnings.', '',
                  'Target GPU seconds are apportioned by generated-token share. Whole-cell goodput includes background delivery, warm-up and drain. '
                  'The same 162 questions and six traffic excerpts appear in the three-way study. Both actions here ran against this allocation’s own standard baseline. '
                  'The score intervals condition on these excerpts and this A6000.', '',
                  '[Audited target stages](target-stages.csv) · [Cells](cells.csv) · [Background intervals](background-by-interval.csv) · [Source hashes](sources.json)', '']
    lines += ['[Frozen design](design.md) · [Formal results](result.json) · [Allocation](slurm-accounting.txt) · [Offline screen](../MIDPOINT.md)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    print(result['status'],result['target_decisions'])


def score_rows(out):
    with (out/'target-stages.csv').open() as f:
        return [dict(panel=int(r['panel']),question=r['question'],arm=r['arm'],timely=int(r['timely']),gpu_s=float(r['gpu_s']))
                for r in csv.DictReader(f)]


def synthesize(study):
    out=Path(study['curated_output'])
    mid=out/'midpoint-live'
    midpoint, base = read(mid/'result.json'),read(out/'result.json')
    if midpoint['status']!='complete' or base['status']!='complete':
        raise ValueError('Project selection requires both complete studies')
    protocol = read(mid/'protocol.json')
    alpha = protocol['selection_alpha']
    main_effects = comparisons(score_rows(out),read(out/'protocol.json'),selection_alpha=alpha)
    mid_effects = comparisons(score_rows(mid),protocol,arms=tuple(MID_ACTIONS),pairs=PAIRS,selection_alpha=alpha)
    decisions = {}
    for arm in (*ARMS[1:],MIDPOINT):
        res = midpoint if arm==MIDPOINT else base
        key = arm+' minus 1:0'
        effect = (mid_effects if arm==MIDPOINT else main_effects)[key]
        for metric,v in effect.items():
            saved=res['comparisons'][key][metric]
            if not math.isclose(v['value'],saved['value'],abs_tol=1e-12) or v['ci95']!=saved['ci95']:
                raise ValueError('Original paired estimates differ')
        e,q = (effect[k]['selection_lower'] for k in ('relative_efficiency_gain','timely_quality_gap'))
        a,std = res['arms'][arm],res['arms']['1:0']
        checks=dict(efficiency=e is not None and e>protocol['relative_efficiency_margin'],
                    quality=q is not None and q>=protocol['timely_quality_margin']-1e-12,
                    background=a['background_violations']==0,power=not res.get('warnings',res.get('power_warnings')),
                    complete=res['status']=='complete')
        decisions[arm]=dict(preselected_requirements=checks,meets_all=all(checks.values()),
                            efficiency_lower=e,quality_lower=q,relative_efficiency_change=effect['relative_efficiency_gain'],
                            timely_quality_change=effect['timely_quality_gap'],tokens_saved=1-a['tokens']/std['tokens'],
                            whole_cell_goodput_change=a['whole_cell_goodput']/std['whole_cell_goodput']-1)
    result=dict(alpha_per_candidate=alpha,candidates=decisions,qualified=[a for a,v in decisions.items() if v['meets_all']],
                distinct_questions=base['questions'],cells=base['cells']+midpoint['cells'],
                target_offers=base['target_decisions']+midpoint['target_decisions'],gpu_seconds=base['gpu_seconds']+midpoint['gpu_seconds'])
    write(out/'project-decision.json',result)
    lines=['# Serving budget decision','',
           (('The selection criteria qualified '+', '.join(NAMES[a] for a in result['qualified'])+'.') if result['qualified']
            else 'Keep the 2,048-token direct answer as the serving default. Each shorter budget missed at least one prespecified requirement.'),'',
           f'The two A6000 allocations covered the same {result["distinct_questions"]} questions and six recorded arrival excerpts. Together '
           f'they produced {result["target_offers"]:,} target offers in {result["cells"]} cells and used {result["gpu_seconds"]/3600:.2f} GPU-hours. '
           'Each comparison uses its own concurrently calibrated experiment’s standard cells.','',
           '| Budget | Tokens saved | Target efficiency change (95% CI) | Timely accuracy change in points (95% CI) | Whole-cell goodput change | Project selection |',
           '|---|---:|---:|---:|---:|---|']
    for arm,v in decisions.items():
        failed=[k for k,val in v['preselected_requirements'].items() if not val]
        verdict='Qualified' if not failed else 'Missed '+', '.join(failed)
        lines.append(f'| {NAMES[arm]} | {100*v["tokens_saved"]:.1f}% | {interval(v["relative_efficiency_change"],100,1)}% | '
                     f'{interval(v["timely_quality_change"],100,1)} | {100*v["whole_cell_goodput_change"]:+.1f}% | {verdict} |')
    lines += ['', 'For selection across the three candidates, each must clear both requirements at a one-sided 98.333% confidence level. '
              'The efficiency lower bound must exceed +5%, and the timely-accuracy lower bound must reach −5 points. Each candidate must also '
              'meet its background deadlines and power checks. The two-sided 95% intervals in the table describe the individual effects. '
              'The original two-candidate study additionally reports its prespecified decisions. Target efficiency uses token-attributed GPU time. '
              'Whole-cell goodput uses observed wall time and includes background requests.', '',
              '[Three-way experiment](README.md) · [Midpoint experiment](midpoint-live/README.md) · [Decision bounds](project-decision.json) · '
              '[Midpoint screen](MIDPOINT.md) · [Offered-load analysis](LOAD-STRATA.md)']
    (out/'PROJECT-DECISION.md').write_text('\n'.join(lines)+'\n')
    print(result['qualified'],result['target_offers'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('report','synthesize'))
    p.add_argument('study',type=Path)
    args=p.parse_args()
    (report if args.command=='report' else synthesize)(read(args.study))
