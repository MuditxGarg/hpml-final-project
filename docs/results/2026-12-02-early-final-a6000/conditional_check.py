"""Freeze, conditionally submit and report an independent fixed-action validation."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time


def pilot_note(pilot, text):
    path = pilot / 'README.md'
    current = path.read_text().split('\n## Independent cohort check\n', 1)[0].rstrip()
    path.write_text(current + '\n\n## Independent cohort check\n\n' + text + '\n\n'
                    '[Prospective design](confirmation-design.md) · [Decision](confirmation-decision.json)\n')


def run(study, command):
    repo, root, bundle, out, pilot = (Path(study[k]) for k in ('repo', 'root', 'bundle', 'curated_output', 'pilot_output'))
    refroot = Path(study['pilot_root'])
    sys.path.insert(0, str(bundle / 'cluster'))
    from controller_study import read, sha, write, verify_bundle
    from controller_report import entry, estimate, gap, phase_background, rows, save_csv
    now = datetime.now(timezone.utc).isoformat()
    if command == 'freeze':
        if (bundle / 'SHA256.json').exists():
            verify_bundle(bundle)
            return
        source = refroot / 'attempt-1/calibration/calibration.json'
        cal = read(source)
        if cal['status'] != 'complete' or not all(cal.get(k) for k in ('light_rate_rps', 'contended_rate_rps')):
            raise ValueError('The pilot calibration has not selected both rates')
        protocol = read(refroot / 'input-bundle/protocol.json')
        protocol.update(cohort_seed=20261211, serving_seeds=[20261210],
                        calibration_ladder=dict(rates_rps=[cal['light_rate_rps'], cal['contended_rate_rps']], diagnose_anchor=False),
                        design_sha256=sha(bundle / 'design.md'))
        write(bundle / 'protocol.json', protocol)
        shutil.copyfile(__file__, bundle / 'cluster/conditional_check.py')
        write(bundle / 'provenance.json', dict(frozen_utc=now, pilot_calibration_sha256=sha(source),
              cohort_freeze=read(root / 'cohort-freeze.json'), source_from=refroot.as_posix(),
              science='Same model, generation code, standard and fixed early-final actions as the pilot. New cohort and reversed order.'))
        write(bundle / 'SHA256.json', {str(p.relative_to(bundle)): sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()})
        verify_bundle(bundle)
        for p in bundle.rglob('*'):
            if p.is_file():
                p.chmod(0o444)
        print('Validation bundle frozen', sha(bundle / 'SHA256.json'))
        return

    verify_bundle(bundle)
    sub = root / 'submission.json'
    if command == 'decide':
        result = read(pilot / 'result.json')
        complete = result.get('status') == 'complete'
        checks = {'two_seed_blocks': complete}
        if complete:
            checks.update(efficiency_gain=result['primary']['value'] > 0, timely_quality=result['timely_quality_difference']['value'] >= -.05 - 1e-12,
                          fixed_background=result['conditions']['fixed-early-final']['background_phase_violations'] == 0,
                          clean_power=not result['power_warnings'])
        merit = all(checks.values())
        within_time = time.time() <= study['queue_cutoff_epoch']
        decision = dict(checked_utc=now, checks=checks, within_window=within_time, merit=merit,
                        pilot_result_sha256=sha(pilot / 'result.json'), bundle_sha256=sha(bundle / 'SHA256.json'))
        if not merit or not within_time:
            decision['status'] = 'screen_not_met' if not merit else 'window_closed'
            write(root / 'decision.json', decision)
            write(pilot / 'confirmation-decision.json', decision)
            reasons = ', '.join(k.replace('_', ' ') for k, yes in checks.items() if not yes)
            pilot_note(pilot, 'The prospective screen did not advance the candidate. The unmet criteria were ' + reasons + '.'
                       if not merit else 'The screening criteria passed after the time available for another complete block.')
            return
        def submit(args, file):
            if file.exists():
                return read(file)['job_id']
            job = subprocess.check_output(list(map(str, args)), text=True).strip().split(';')[0]
            if not job.isdigit():
                raise RuntimeError(f'Unexpected submission reply {job}')
            write(file, dict(job_id=job, checked_utc=now, command=list(map(str, args))))
            return job
        job = submit(['sbatch', '--parsable', '--job-name=latte-early-final-check', '--time=00:42:00', '--time-min=00:38:00',
            '--deadline=2026-12-02T14:39:00', '--chdir='+str(repo), '--output='+str(root/'gpu-%j.out'), '--error='+str(root/'gpu-%j.err'),
            bundle/'cluster/run_controller_study.sbatch', Path(study['assets'])/'gpu-env/bin/python', bundle/'cluster/controller_study.py',
            root/'study.json', root/'attempt-1', '2520'], sub)
        post = submit(['sbatch', '--parsable', '--job-name=latte-early-final-check-report', '--dependency=afterany:'+job,
            '--chdir='+str(repo), '--output='+str(root/'report-%j.out'), '--error='+str(root/'report-%j.err'),
            root/'report.sbatch', repo/'.venv/bin/python', bundle/'cluster/conditional_check.py', 'report', root/'study.json'],
            root/'postprocessing-submission.json')
        decision.update(status='submitted', gpu_job=job, report_job=post)
        write(root/'decision.json', decision)
        write(pilot/'confirmation-decision.json', decision)
        out.mkdir(exist_ok=True)
        for name in ('design.md', 'protocol.json', 'policies.json', 'SHA256.json', 'provenance.json'):
            shutil.copyfile(bundle/name, out/name)
        shutil.copyfile(bundle/'cohort/plan.json', out/'cohort.json')
        (out/'README.md').write_text(f'# Independent early-final check\n\nGPU job {job} was submitted after the pilot met its screening criteria. [Study design](design.md)\n')
        pilot_note(pilot, f'The pilot met the prospective screen. GPU job {job} was submitted for a disjoint 50-question check. '
                   f'[Independent study](../{out.name}/README.md)')
        submit_record=repo/'evaluation-results/gpu-jobs'/f'submission-{job}.json'
        write(submit_record, dict(read(sub), study_root=str(root), scheduler_state='SUBMITTED', report=str(out/'README.md'),
                                  parent_pilot_job=read(refroot/'submission.json')['job_id'], report_job=post))
        (repo/'evaluation-resources/latest-gpu-submission.txt').write_text(str(submit_record)+'\n')
        return

    attempt=root/'attempt-1'
    job=read(sub)['job_id']
    accounting=subprocess.check_output(['sacct','-j',job,'-P','--format=JobID,State,ExitCode,Start,End,ElapsedRaw,TimelimitRaw,AllocTRES%90,NodeList'],text=True)
    (out/'slurm-accounting.txt').write_text(accounting)
    gpu=next(row for row in csv.DictReader(accounting.splitlines(),delimiter='|') if row['JobID']==job)
    details=dict(gpu_job=job, gpu_seconds=int(gpu['ElapsedRaw']), scheduler=gpu, raw_root=str(root))
    def write_result():
        write(out / 'result.json', details)
        record = repo / 'evaluation-results/gpu-jobs' / f'submission-{job}.json'
        if record.exists():
            write(record, dict(read(record), scheduler_state=gpu['State'], node=gpu['NodeList'],
                  elapsed_seconds=details['gpu_seconds'], current_stage='complete',
                  allocations_ended=True, measured_result=details['status']))
    for name, dest in (('hardware.json','hardware.json'),('execution.json','execution.json'),('calibration/calibration.json','calibration.json')):
        if (attempt/name).exists():
            shutil.copyfile(attempt/name,out/dest)
    runpath=attempt/'runs/seed-20261210'
    manifest=read(runpath/'manifest.json') if (runpath/'manifest.json').exists() else {}
    if not manifest.get('completed'):
        details.update(status='no_complete_block', execution=read(attempt/'execution.json') if (attempt/'execution.json').is_file() else None)
        write_result()
        (out/'README.md').write_text('# Independent early-final check\n\nA complete three-condition block was unavailable. '
                                      '[Job accounting](slurm-accounting.txt) · [Execution details](result.json)\n')
        pilot_note(pilot, f'The pilot met the screen. The follow-up produced no complete block. [Independent study](../{out.name}/README.md)')
        return
    block=runpath/manifest['completed'][0]
    if read(block/'order.json') != [[1,0],'fixed-early-final',[0,0]]:
        raise ValueError('The independently frozen cell order was not executed')
    if not (runpath/'summary.json').exists():
        subprocess.run([str(Path(study['assets'])/'gpu-env/bin/python'),'-B',str(bundle/'source/15_matched_real_answers.py'),
            'score','--out',str(runpath),'--gold',str(bundle/'cohort/gold.json'),'--draws','2000'],check=True)
    summary=read(runpath/'summary.json')
    scored=rows(runpath/'scored.jsonl')
    ids={r['id'] for r in read(bundle/'cohort/plan.json')['questions']}
    cells=read(block/'cells.json')
    if len(ids)!=50 or len(cells)!=3 or len(scored)!=100 or {entry(c) for c in cells}!={'1:0','fixed-early-final','0:0'}:
        raise ValueError('Incomplete confirmation cohort, cell set or denominator')
    phases=[]; reference=None
    loose=summary['latency_targets_s']['loose']
    for c in cells:
        trace=rows(block/(c['cell']+'.jsonl'))
        signature=sorted((r['id'],r['at_s'],r['stream'],r.get('phase'),r.get('question_id'),r.get('prompt_index')) for r in trace)
        if reference is not None and signature!=reference:
            raise ValueError('Mismatched confirmation workload')
        reference=signature
        for phase in manifest['schedules']['square'][1:]:
            background=[r for r in trace if r['stream']=='background' and r['measured'] and r['phase']==phase['phase']]
            phases.append(dict(condition=entry(c),phase=phase['phase'],**phase_background(background,loose)))
    conditions={}
    for a in summary['actions']:
        name=entry(a);group=[r for r in scored if entry(r)==name]
        if len(group)!=50 or {r['question'] for r in group}!=ids or any(r['job']!=1 for r in group):
            raise ValueError('Scored rows do not preserve all paired offers')
        expected='1:0' if name=='1:0' else '1:0+final@1024'
        if any(r['chosen'] not in (None,expected) for r in group):
            raise ValueError('Fixed action did not follow protocol')
        cell=next(c for c in summary['cells'] if entry(c)==name)
        conditions[name]=dict(jobs=50, timely=cell['target_correct_loose'], eventual=cell['target_correct'],
            tokens=cell['target_tokens'], efficiency=a['correct_within_loose_per_gpu_s']['value'],
            whole_cell_goodput=cell['goodput_loose_per_gpu_s'], background_phase_violations=sum(not p['meets_loose'] for p in phases if p['condition']==name))
    ef=gap(summary,'fixed-early-final','1:0','correct_within_loose_per_gpu_s')
    quality=gap(summary,'fixed-early-final','1:0','correct_within_loose')
    satisfies=ef['ci95'][0]>0 and quality['ci95'][0]>=-.05 - 1e-12 and not (conditions['fixed-early-final']['background_phase_violations'] or summary['warnings'])
    details.update(status='complete',seed=20261210,questions=50,cells=3,target_decisions=100,conditions=conditions,
                   efficiency_difference=ef,quality_difference=quality,joint_criteria=satisfies,background_phases=len(phases),
                   background_violations=sum(not p['meets_loose'] for p in phases),power_warnings=summary['warnings'],loose_latency_s=loose)
    cal=read(out/'calibration.json')
    expected_rates=read(bundle/'protocol.json')['calibration_ladder']['rates_rps']
    if cal['status'] != 'complete' or [cal['light_rate_rps'], cal['contended_rate_rps']] != expected_rates:
        raise ValueError('The fresh calibration did not reproduce the two prespecified rates')
    write_result()
    save_csv(out/'background-by-phase.csv',phases)
    for name in ('manifest.json','summary.json','scored.jsonl'):
        shutil.copyfile(runpath/name,out/name)
    lines=['# Early final on an independent cohort with reversed order','',
        f'Fixed early final minus standard cheap measured **{estimate(ef)} correct on-time answers per attributed GPU-second**. '
        f'The timely-correct fraction difference was {estimate(quality)}. The joint confidence and background criteria '
        f'were {"met" if satisfies else "unresolved or missed"} in this check.','',
        '| Condition | Timely / jobs | Eventual correct | Tokens | Timely / attributed GPU-s | Whole-cell goodput / s |',
        '|---|---:|---:|---:|---:|---:|']
    for name in ('1:0','fixed-early-final'):
        c=conditions[name];lines.append(f'| {name} | {c["timely"]}/50 | {c["eventual"]} | {c["tokens"]:,} | {c["efficiency"]:.3f} | {c["whole_cell_goodput"]:.3f} |')
    lines+=['',f'The 50 questions exclude the 175 earlier live IDs. Standard cheap ran first, fixed early final second and the background control third. '
            f'Fresh calibration accepted {cal["light_rate_rps"]:g} and {cal["contended_rate_rps"]:g} background requests/s, with a loose deadline of {loose:.3f} seconds. '
            f'{details["background_violations"]} of {len(phases)} background checks failed. The power check recorded {len(summary["warnings"])} warnings.','',
            'Intervals resample 50 paired questions. This check has one serving seed and a different server and question cohort. '
            'The earlier pilot is reported separately. [Pilot results](../'+pilot.name+'/README.md) · [Study design](design.md) · '
            '[Full results](result.json) · [Background phases](background-by-phase.csv) · [Allocation](slurm-accounting.txt)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    pilot_note(pilot,'The prospective check ran on 50 separate questions with standard cheap first. Fixed early final minus cheap measured '
               f'{estimate(ef)} on efficiency and {estimate(quality)} on the timely-correct fraction. [Independent study](../{out.name}/README.md)')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['freeze','decide','report'])
    parser.add_argument('study',type=Path)
    args=parser.parse_args()
    run(json.loads(args.study.read_text()),args.command)
