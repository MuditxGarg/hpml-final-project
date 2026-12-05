"""Audit the matched three-budget study and analyze paired outcomes within the frozen panels."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

from controller_report import phase_background, save_csv
from controller_study import read, sha, verify_bundle, write

ARMS = ('1:0', 'cap-only', 'cap-plus-final')
CONTROL = '0:0'
LABEL = {'1:0':'Standard cheap', 'cap-only':'Cap only', 'cap-plus-final':'Cap plus final', CONTROL:'Background only'}
ACTIONS = {'1:0':'1:0', 'cap-only':'1:0+cap@1024', 'cap-plus-final':'1:0+final@1024'}


def json_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def condition(row):
    return row.get('policy') or f'{row["n"]}:{row["budget"]}'


def check_target(job, scored, expected_action, cell, gold, deadlines, grader, recorded_action):
    q = job['question_id']
    if scored['question'] != q or scored['job'] != 1 or scored['phase'] != job['phase'] or scored['status'] != job['status']:
        raise ValueError(f'Target denominator or schedule mismatch for {q}')
    choice = recorded_action(job)
    allowed = (expected_action,) if isinstance(expected_action, str) else expected_action
    if choice != scored['chosen'] or (choice is not None and choice not in allowed):
        raise ValueError(f'Wrong action for {q} in {expected_action}')
    expected_action = choice or allowed[0]
    correct = int(job['status'] == 'completed' and job.get('pred') is not None and grader.is_correct(gold[q], job['pred']))
    timely = int(correct and job['latency_s'] <= deadlines['loose'])
    timely_tight = int(correct and job['latency_s'] <= deadlines['tight'])
    stages = [stage for part in job.get('parts', []) for stage in part['stages']]
    charged = [s.get('response', {}).get('usage', {}).get('completion_tokens', 0) for s in stages]
    if not cell['generation_tokens'] and any(charged):
        raise ValueError('Charged target tokens with no observed serving tokens')
    cost = cell['cell_wall_s'] * sum(charged) / cell['generation_tokens'] if cell['generation_tokens'] else 0.
    if (correct != scored['correct'] or timely != scored['correct_loose'] or timely_tight != scored['correct_tight'] or sum(charged) != scored['tokens']
            or not math.isclose(cost, scored['gpu_s'], abs_tol=1e-10)):
        raise ValueError(f'Symbolic grade, deadline or stage charge mismatch for {q}')
    cap = int(expected_action.split('@')[1]) if '@' in expected_action else 2048
    allows_final = '+final@' in expected_action
    if stages and (stages[0]['stage'] != 'nothinking' or stages[0]['request']['max_tokens'] != cap):
        raise ValueError(f'Incorrect initial generation cap for {q}')
    final = len(stages) == 2
    if len(stages) > 2 or (final and (not allows_final or stages[1]['stage'] != 'final'
                            or stages[1]['request']['max_tokens'] != 48 or stages[1]['request']['temperature'] != 0)):
        raise ValueError(f'Unexpected second stage for {q}')
    if final and (charged[0] != cap or stages[0]['response']['choices'][0]['finish_reason'] != 'length'):
        raise ValueError(f'Final requested without reaching the cap for {q}')
    first_choice = (stages[0].get('response', {}).get('choices') or [{}])[0] if stages else {}
    text = first_choice.get('text')
    first_pred = grader.last_boxed(text) if text is not None else None
    if final and grader.norm_key(first_pred) is not None:
        raise ValueError(f'Continuation after a usable first answer for {q}')
    if job['status'] in ('completed', 'no_answer') and stages:
        if allows_final and (first_choice['finish_reason']=='length' and grader.norm_key(first_pred) is None) != final:
            raise ValueError(f'Unexpected continuation decision for {q}')
        answer = grader.last_boxed('\\boxed{' + stages[-1]['response']['choices'][0]['text']) if final else first_pred
        if grader.norm_key(answer) != grader.norm_key(job.get('pred')):
            raise ValueError(f'Recorded prediction differs from answer extraction for {q}')
    example_seed = int(hashlib.sha256(f'{scored["seed"]}:{q}:0'.encode()).hexdigest()[:8], 16) % (2**31)
    if any(stage['request']['seed'] != example_seed for stage in stages):
        raise ValueError(f'Incorrect generation seed for {q}')
    return dict(seed=scored['seed'], question=q, arm=condition(scored), phase=job['phase'], status=job['status'],
                correct=correct, timely=timely, timely_tight=timely_tight, tokens=sum(charged), gpu_s=cost, latency_s=job.get('latency_s'),
                cap_reached=first_choice.get('finish_reason') == 'length', first_tokens=charged[0] if charged else 0,
                first_text_sha256=hashlib.sha256(text.encode()).hexdigest() if text is not None else None,
                final_stage=final, final_tokens=charged[1] if final else 0,
                final_seconds=stages[1].get('seconds') if final else None)


def collect(root, bundle, actions=ACTIONS, layout_path=None):
    sys.path.insert(0, str(bundle/'source'))
    import math_verify  # The symbolic backend is required for the independent grade.
    import answer_scoring
    from matched_real_answers import recorded_action
    protocol, gold = (read(bundle/f) for f in ('protocol.json','cohort/gold.json'))
    layout = read(layout_path or bundle/'arrivals.json')
    complete, target_rows, cells_out, phases_out, timing, warnings = [], [], [], [], [], []
    for seed in protocol['serving_seeds']:
        run = root/'attempt-1/runs'/f'seed-{seed}'
        mp = run/'manifest.json'
        if not mp.exists() or not read(mp).get('completed'):
            continue
        manifest = read(mp)
        if manifest['completed'] != [f'seed-{seed}-recorded'] or manifest['status'] != 'complete':
            raise ValueError(f'Unexpected completed block list for {seed}')
        block = run/manifest['completed'][0]
        planned = layout['blocks'][str(seed)]
        if read(block/'order.json') != planned['order']:
            raise ValueError(f'Cell order differs from the frozen order in {seed}')
        summary = read(run/'summary.json')
        scores = json_rows(run/'scored.jsonl')
        lookup = {(condition(r),r['question']):r for r in scores}
        trace = read(block/'trace.json')
        schedule = trace['schedule']
        measurement = [e for e in trace['events'] if e['measured']]
        if len(measurement) != len(planned['arrivals']):
            raise ValueError(f'Changed arrival count in {seed}')
        for e, (fraction, q) in zip(measurement, planned['arrivals']):
            expected_time = trace['warmup_s'] + fraction * trace['duration_s']
            expected_stream = 'background' if q is None else 'target'
            if e.get('question_id') != q or e['stream'] != expected_stream:
                raise ValueError('Slot identity differs from the recorded workload')
            if not math.isclose(e['at_s'], expected_time, abs_tol=1e-8):
                raise ValueError('Invocation time differs from the recorded workload')
            timing.append(dict(seed=seed, panel=planned['panel'], at_s=e['at_s']-trace['warmup_s'], stream=e['stream']))
        if (len(lookup) != len(scores) or len(scores) != len(actions)*protocol['questions_per_block']
                or len({v for _,v in planned['arrivals'] if v is not None}) != protocol['questions_per_block']):
            raise ValueError('Incomplete or duplicated target scores')
        raw_cells = read(block/'cells.json')
        if len(raw_cells) != len(actions)+1 or {condition(c) for c in raw_cells} != {*actions, CONTROL}:
            raise ValueError('Missing condition in the matched block')
        deadlines = summary['latency_targets_s']
        for position, cell in enumerate(raw_cells):
            arm = condition(cell)
            expected_arm = planned['order'][position]
            if arm != (expected_arm if isinstance(expected_arm, str) else ':'.join(map(str,expected_arm))):
                raise ValueError('Measured conditions differ from the frozen running order')
            data = json_rows(block/(cell['cell']+'.jsonl'))
            if len(data) != len(trace['events']) or any(any(r.get(k)!=v for k,v in e.items()) for r,e in zip(data,trace['events'])):
                raise ValueError(f'Arrivals, background payload or target identities differ in {seed}/{arm}')
            summary_cell, = [c for c in summary['cells'] if condition(c)==arm]
            for phase in schedule:
                if phase['phase'] == 'warmup':
                    continue
                bg = [j for j in data if j['measured'] and j['stream']=='background' and j['phase']==phase['phase']]
                phases_out.append(dict(seed=seed, panel=planned['panel'], arm=arm, phase=phase['phase'], **phase_background(bg,deadlines['loose'])))
            these_targets = [j for j in data if j['measured'] and j['stream']=='target']
            if arm == CONTROL:
                if any(j['status']!='not_offered_control' for j in these_targets):
                    raise ValueError('Unexpected control target work')
            else:
                checked = [check_target(j,lookup.pop((arm,j['question_id'])),actions[arm],cell,gold,deadlines,answer_scoring,recorded_action)
                           for j in these_targets]
                if sum(r['timely'] for r in checked) != summary_cell['target_correct_loose']:
                    raise ValueError('Timely count differs from the serving summary')
                target_rows.extend(dict(r,panel=planned['panel']) for r in checked)
            cells_out.append(dict(seed=seed, panel=planned['panel'], arm=arm, position=position+1,
                wall_s=cell['cell_wall_s'], measured_bg=summary_cell['background_jobs'],
                timely_bg=summary_cell['background_within_loose'], timely_target=summary_cell['target_correct_loose'],
                whole_cell_goodput=summary_cell['goodput_loose_per_gpu_s'], preemptions=summary_cell['preemptions'],
                mean_power_w=summary_cell['gpu_power_mean_w'], tokens=cell['generation_tokens'],
                window_s=trace['duration_s'], trace_sha256=sha(block/'trace.json')))
        if lookup:
            raise ValueError('Unmatched scored targets')
        complete.append(seed)
        warnings.extend(f'{seed}: {w}' for w in summary['warnings'])
    return dict(seeds=complete, targets=target_rows, cells=cells_out, phases=phases_out, timing=timing, warnings=warnings)


def finite_interval(point, draws):
    valid = draws[np.isfinite(draws)]
    if not np.isfinite(point) or len(valid) != len(draws):
        return dict(value=float(point) if np.isfinite(point) else None, ci95=None)
    return dict(value=float(point), ci95=np.quantile(valid,[.025,.975]).tolist())


def comparisons(records, protocol, arms=ARMS, pairs=((1,0),(2,0),(2,1)), selection_alpha=None):
    """Resample distinct questions inside panels and carry every serving repeat together."""
    rng = np.random.default_rng(protocol['analysis_seed'])
    draws = protocol['analysis_bootstrap_draws']
    sampled = np.zeros((draws,len(arms),3))
    observed = np.zeros((len(arms),3))
    for panel in sorted({r['panel'] for r in records}):
        group = [r for r in records if r['panel']==panel]
        questions = sorted({r['question'] for r in group})
        idx = {q:i for i,q in enumerate(questions)}
        data = np.zeros((len(questions), len(arms), 3))
        for r in group:
            data[idx[r['question']],arms.index(r['arm'])] += (1,r['timely'],r['gpu_s'])
        if np.any(data[:,:,0] != data[0,0,0]):
            raise ValueError('Unbalanced pairs inside a panel')
        observed += data.sum(axis=0)
        multiplicities = rng.multinomial(len(questions), [1/len(questions)]*len(questions), size=draws)
        sampled += (multiplicities @ data.reshape(len(questions),-1)).reshape(draws,len(arms),3)
    def metrics(arr, a, b):
        with np.errstate(divide='ignore', invalid='ignore'):
            eff = arr[...,1] / arr[...,2]
            quality = arr[...,1] / arr[...,0]
            return {'relative_efficiency_gain':eff[...,a]/eff[...,b]-1, 'efficiency_gap':eff[...,a]-eff[...,b],
                    'timely_quality_gap':quality[...,a]-quality[...,b]}
    out = {}
    for a,b in pairs:
        point, repl = metrics(observed,a,b), metrics(sampled,a,b)
        measures = {k:finite_interval(point[k],repl[k]) for k in point}
        if selection_alpha is not None:
            for k,v in measures.items():
                v['selection_lower'] = float(np.quantile(repl[k],selection_alpha)) if v['ci95'] is not None else None
        out[arms[a]+' minus '+arms[b]] = measures
    return out


def describe(collected, protocol):
    records, phases, cells = (collected[k] for k in ('targets','phases','cells'))
    complete = collected['seeds'] == protocol['serving_seeds']
    res = dict(status='complete' if complete else 'partial', seeds=collected['seeds'], cells=len(cells),
               questions=len({r['question'] for r in records}), target_decisions=len(records), background_checks=len(phases),
               background_violations=sum(not v['meets_loose'] for v in phases), power_warnings=collected['warnings'])
    if not records:
        return res
    if complete and (res['questions'] != protocol['questions'] or
                     res['background_checks'] != len(cells)*protocol['measurement_phases'] or
                     set(Counter((r['question'],r['arm']) for r in records).values()) != {2}):
        raise ValueError('Complete study requires two serving repeats per question and the planned background intervals')
    arms = {}
    for arm in ARMS:
        rows = [r for r in records if r['arm']==arm]
        selected = [c for c in cells if c['arm']==arm]
        timely = sum(r['timely'] for r in rows)
        cost = sum(r['gpu_s'] for r in rows)
        tokens = sum(r['tokens'] for r in rows)
        arms[arm] = dict(jobs=len(rows), eventual_correct=sum(r['correct'] for r in rows), timely=timely,
            timely_tight=sum(r['timely_tight'] for r in rows),
            tokens=tokens, attributed_gpu_s=cost, efficiency=timely/cost if cost else None,
            statuses=dict(Counter(r['status'] for r in rows)), first_at_least_1024=sum(r['first_tokens']>=1024 for r in rows),
            first_tokens_past_1024=sum(max(0,r['first_tokens']-1024) for r in rows),
            final_calls=sum(r['final_stage'] for r in rows), final_tokens=sum(r['final_tokens'] for r in rows),
            final_timely=sum(r['timely'] for r in rows if r['final_stage']), preemptions=sum(c['preemptions'] for c in selected),
            whole_cell_goodput=sum(c['timely_bg']+c['timely_target'] for c in selected)/sum(c['wall_s'] for c in selected),
            background_violations=sum(not x['meets_loose'] for x in phases if x['arm']==arm))
    gaps = comparisons(records,protocol)
    guards = {}
    for arm in ARMS[1:]:
        contrast = gaps[arm+' minus 1:0']
        eff = contrast['relative_efficiency_gain']['ci95']
        quality = contrast['timely_quality_gap']['ci95']
        checks = dict(all_blocks=complete, efficiency=eff is not None and eff[0]>protocol['relative_efficiency_margin'],
                      quality=quality is not None and quality[0]>=protocol['timely_quality_margin']-1e-12,
                      background=arms[arm]['background_violations']==0, power=not collected['warnings'])
        guards[arm] = dict(checks=checks, supports_change=all(checks.values()))
    by = {(r['seed'],r['question'],r['arm']):r for r in records}
    pairs = []
    for seed,q,arm in by:
        if arm != 'cap-only':
            continue
        a,b = by[seed,q,'cap-only'],by[seed,q,'cap-plus-final']
        pairs.append(dict(seed=seed, question=q, cap_timely=a['timely'], final_timely=b['timely'],
                          first_text_equal=a['first_text_sha256'] is not None and a['first_text_sha256']==b['first_text_sha256'],
                          final_requested=b['final_stage']))
    paired = dict(offers=len(pairs), both=sum(p['cap_timely'] and p['final_timely'] for p in pairs),
                  cap_only=sum(p['cap_timely'] and not p['final_timely'] for p in pairs),
                  final_only=sum(p['final_timely'] and not p['cap_timely'] for p in pairs),
                  neither=sum(not p['cap_timely'] and not p['final_timely'] for p in pairs),
                  same_initial_text=sum(p['first_text_equal'] for p in pairs),
                  same_initial_and_triggered=sum(p['first_text_equal'] and p['final_requested'] for p in pairs),
                  timely_finals_same_initial_and_triggered=sum(p['first_text_equal'] and p['final_requested'] and p['final_timely'] for p in pairs))
    standard_cells = {c['seed']:c['whole_cell_goodput'] for c in cells if c['arm']=='1:0'}
    whole_cell = {arm: [dict(seed=c['seed'], relative_change=c['whole_cell_goodput']/standard_cells[c['seed']]-1)
                        for c in cells if c['arm']==arm] for arm in ARMS[1:]}
    res.update(arms=arms, comparisons=gaps, decisions=guards, paired_caps=paired, whole_cell_by_block=whole_cell)
    return res


def interval(metric, scale=1, digits=3):
    if metric['ci95'] is None:
        return 'unavailable'
    x,lo,hi = (scale*v for v in (metric['value'], *metric['ci95']))
    return f'{x:+.{digits}f} [{lo:+.{digits}f}, {hi:+.{digits}f}]'


def plot(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    result = read(out/'result.json')
    if not result.get('arms'):
        return
    figdir = out/'figures'
    figdir.mkdir(exist_ok=True)
    fig, axes = plt.subplots(1,2,figsize=(9.6,2.9),sharey=True,layout='constrained')
    for ax,(metric,title,margin) in zip(axes, [('relative_efficiency_gain','Target efficiency change (%)',5),
                                                ('timely_quality_gap','Timely accuracy change (percentage points)',-5)]):
        ax.axvline(0,color='#444',lw=1)
        ax.axvline(margin,color='#ae5424',ls='--',lw=1.2,label='Decision threshold')
        for idx,arm in enumerate(ARMS[1:]):
            stat = result['comparisons'][arm+' minus 1:0'][metric]
            if stat['ci95'] is not None:
                low,high = np.asarray(stat['ci95'])*100
                ax.plot([low,high],[idx,idx],'|-',color='#05676e',lw=2,ms=9)
                ax.plot(100*stat['value'],idx,'o',color='#05676e')
        ax.set_yticks([0,1], [LABEL[arm] for arm in ARMS[1:]])
        ax.set_ylim(1.65,-.45)
        ax.set_xlabel(title)
        ax.grid(axis='x',alpha=.18)
        ax.spines[['top','right']].set_visible(False)
    axes[0].legend(loc='lower left',fontsize=8,frameon=False)
    fig.suptitle('Paired differences from standard cheap inference')
    fig.supxlabel(f'{result["questions"]} questions. Intervals resample questions within panels and keep serving repeats together.',fontsize=9)
    for ext in ('png','pdf'):
        fig.savefig(figdir/('budget-comparison.'+ext),dpi=180)
    plt.close(fig)

    with (out/'replayed-arrivals.csv').open() as f:
        timings = list(csv.DictReader(f))
    with (out/'cells.csv').open() as f:
        windows = {int(c['seed']):float(c['window_s']) for c in csv.DictReader(f)}
    fig,axes = plt.subplots(len(result['seeds']),1,figsize=(8.4,1.05*len(windows)+1.2),sharex=True,sharey=True,
                            squeeze=False, layout='constrained')
    for ax,seed in zip(axes[:,0],result['seeds']):
        t = [float(r['at_s']) for r in timings if int(r['seed'])==seed and r['stream']=='background']
        edges = np.linspace(0,windows[seed],max(2, math.ceil(windows[seed]/5)+1))
        counts,_ = np.histogram(t,edges)
        ax.stairs(counts/np.diff(edges),edges,color='#05676e',linewidth=1.15,fill=False)
        ax.axhline(len(t)/windows[seed],ls='--',lw=.8,color='#707070')
        ax.set_ylabel(str(seed),rotation=0,ha='right',va='center',fontsize=8)
        ax.spines[['top','right']].set_visible(False)
    axes[-1,0].set_xlabel('Seconds after warm-up')
    fig.suptitle('Replayed background arrivals per second',fontsize=13)
    fig.supxlabel('Approximately five-second bins. The dashed line shows the block average.',fontsize=9)
    for ext in ('png','pdf'):
        fig.savefig(figdir/('recorded-arrivals.'+ext),dpi=170)
    plt.close(fig)


def write_report(out, result, calibration):
    text = ['# Three direct-answer budgets on recorded arrivals', '',
            f'{len(result["seeds"])}/6 serving blocks completed on {result["questions"]} distinct questions. '
            f'The {result["cells"]} matched cells produced {result["target_decisions"]} real target decisions. '
            f'The A6000 allocation lasted {result["gpu_seconds"]/3600:.2f} hours.', '']
    if result.get('arms'):
        winners = [LABEL[k] for k,v in result['decisions'].items() if v['supports_change']]
        text.append(('The prespecified joint criteria qualified ' + ' and '.join(winners) + '.')
                    if winners else 'Standard cheap remains the recommended default under the prespecified decision criteria.')
        text += ['', '| Condition | Timely correct / offered | Eventual correct | Generated target tokens | Timely / attributed GPU-s | Whole-cell goodput / s | Background intervals missed |',
                 '|---|---:|---:|---:|---:|---:|---:|']
        for arm,a in result['arms'].items():
            text.append(f'| {LABEL[arm]} | {a["timely"]}/{a["jobs"]} | {a["eventual_correct"]} | {a["tokens"]:,} | '
                        f'{a["efficiency"]:.3f} | {a["whole_cell_goodput"]:.3f} | {a["background_violations"]} |')
        text += ['', '## Paired comparisons', '',
                 '| Comparison | Relative efficiency change (%) | Absolute efficiency difference | Timely accuracy difference (percentage points) |',
                 '|---|---:|---:|---:|']
        for name,comp in result['comparisons'].items():
            l,r = name.split(' minus ')
            text.append(f'| {LABEL[l]} minus {LABEL[r]} | {interval(comp["relative_efficiency_gain"],100,1)} | '
                        f'{interval(comp["efficiency_gap"])} | {interval(comp["timely_quality_gap"],100,1)} |')
        text += ['', 'Intervals use 10,000 paired resamples within panels. The two candidate decisions require a lower efficiency bound above +5%, '
                 'a lower timely-accuracy bound of at least −5 points, all candidate background intervals on time and clean power comparisons.', '']
        for arm,guard in result['decisions'].items():
            misses = [k for k,v in guard['checks'].items() if not v]
            text.append(f'- {LABEL[arm]} ' + ('met all criteria.' if not misses else 'fell short on ' + ', '.join(misses) + '.'))
        a = result['arms']['cap-plus-final']
        p = result['paired_caps']
        text += ['', '![Paired efficiency and timely accuracy](figures/budget-comparison.png)', '',
                 '## What the final request added', '',
                 f'The cap-plus-final strategy requested {a["final_calls"]} continuations, generated {a["final_tokens"]:,} continuation tokens '
                 f'and delivered {a["final_timely"]} correct answers on time after a continuation. Across the two live capped arms, '
                 f'{p["both"]} offers were timely and correct in both, {p["cap_only"]} only with the cap alone, '
                 f'{p["final_only"]} only with the continuation policy and {p["neither"]} in neither. '
                 f'The initial generated texts matched exactly on {p["same_initial_text"]}/{p["offers"]} paired offers. '
                 f'Among {p["same_initial_and_triggered"]} matching prefixes followed by a final request, '
                 f'{p["timely_finals_same_initial_and_triggered"]} yielded a timely correct answer.', '',
                 '## Workload and system checks', '',
                 f'Fresh calibration selected {calibration["light_rate_rps"]:g} and {calibration["contended_rate_rps"]:g} background requests/s. '
                 f'The loose deadline was {calibration["latency_targets_s"][-1]:.3f} seconds. Across all cells, '
                 f'{result["background_violations"]}/{result["background_checks"]} interval checks exceeded the deadline or lacked a finite p95. '
                 f'The power check produced {len(result["power_warnings"])} warnings. '
                 'Whole-cell goodput counts both timely correct targets and timely background requests per wall-clock second. Its denominator includes warm-up and drain.', '',
                 '![Background arrival rates](figures/recorded-arrivals.png)', '',
                 '## Deadline sensitivity', '',
                 f'As a secondary check, the tight deadline was {calibration["latency_targets_s"][0]:.3f} seconds. '
                 'Each column counts correct target answers out of the same offers.', '',
                 '| Strategy | Tight deadline | Loose deadline | With no latency cutoff |',
                 '|---|---:|---:|---:|']
        for arm,a in result['arms'].items():
            text.append(f'| {LABEL[arm]} | {a["timely_tight"]}/{a["jobs"]} | {a["timely"]}/{a["jobs"]} | {a["eventual_correct"]}/{a["jobs"]} |')
        text += ['',
                 'Invocation spacing comes from six time-scaled excerpts of the Azure conversation trace. Background prompts and generation lengths '
                 'come from this project. Target GPU time is estimated by generated-token share. The intervals condition on one server, '
                 'six excerpts and the historically explored MATH-500 corpus. [Azure trace documentation](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md) · '
                 '[Patel et al., Splitwise, ISCA 2024](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/)', '']
    text += ['[Frozen design](design.md) · [Formal results](result.json) · [Execution](execution.json) · [Allocation](slurm-accounting.txt)']
    if result.get('arms'):
        text += ['', '[Cells](cells.csv) · [Target stages](target-stages.csv) · [Background by interval](background-by-interval.csv) · '
                 '[Recorded arrivals](arrivals.json) · [Source hashes](sources.json) · [Figure PDF](figures/budget-comparison.pdf)']
    (out/'README.md').write_text('\n'.join(text)+'\n')


def report(study):
    root,bundle,out = (Path(study[k]) for k in ('root','bundle','curated_output'))
    verify_bundle(bundle)
    protocol = read(bundle/'protocol.json')
    job = read(root/'submission.json')['job_id']
    accounting = subprocess.check_output(['sacct','-X','-j',job,'-P','-o','JobID,State,ExitCode,Start,End,ElapsedRaw,TimelimitRaw,AllocTRES%100,NodeList'],text=True)
    (out/'slurm-accounting.txt').write_text(accounting)
    gpu, = [v for v in csv.DictReader(accounting.splitlines(),delimiter='|') if v['JobID']==job]
    if gpu['State'] in ('PENDING','RUNNING','COMPLETING','CONFIGURING'):
        raise RuntimeError('GPU job is still active')
    collected = collect(root,bundle)
    result = describe(collected,protocol)
    result.update(gpu_job=job, gpu_seconds=int(gpu['ElapsedRaw']), scheduler_state=gpu['State'],
                  checked_utc=datetime.now(timezone.utc).isoformat(), bundle_sha256=sha(bundle/'SHA256.json'))
    write(out/'result.json',result)
    for src,dest in [('execution.json','execution.json'),('hardware.json','hardware.json'),('calibration/calibration.json','calibration.json')]:
        path=root/'attempt-1'/src
        if path.is_file():
            shutil.copyfile(path,out/dest)
    if collected['targets']:
        save_csv(out/'target-stages.csv',collected['targets'])
        save_csv(out/'background-by-interval.csv',collected['phases'])
        save_csv(out/'cells.csv',collected['cells'])
        save_csv(out/'replayed-arrivals.csv',collected['timing'])
        scores = [root/'attempt-1/runs'/f'seed-{s}'/'scored.jsonl' for s in collected['seeds']]
        with (out/'scored.jsonl').open('wb') as f:
            for src in scores:
                f.write(src.read_bytes())
        write(out/'sources.json',dict(raw_root=str(root), bundle_sha256=result['bundle_sha256'],
              report_sha256=sha(Path(__file__)), scored_sources={str(p.relative_to(root)):sha(p) for p in scores},
              audit='All traced arrivals matched the frozen slots and cell orders. All target grades, denominators, billed stages and attributed costs were independently recomputed.'))
        subprocess.run([str(Path(study['repo'])/'.venv/bin/python'),'-B',__file__,'plot',str(out)],check=True)
    cal = read(out/'calibration.json') if (out/'calibration.json').is_file() else None
    write_report(out,result,cal)
    print(json.dumps({k:result[k] for k in ('status','questions','target_decisions','gpu_seconds')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['report','plot'])
    parser.add_argument('path',type=Path)
    args = parser.parse_args()
    if args.command == 'plot':
        plot(args.path)
    else:
        report(read(args.path))
