"""Freeze matched A100 workloads and apply the prespecified switching-load decision."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import shutil
import sys
import tempfile

from controller_study import read, sha, verify_bundle, write

REPO = Path(__file__).resolve().parents[1]
PIPELINE = REPO / 'tcr_pipeline_full/tcr_pipeline'
sys.path.insert(0, str(PIPELINE))
from matched_real_answers import cell_order, digest, make_trace, schedule_phases
from load_policy import KV_MEAN_WINDOW_S, Quota

RESULTS = REPO / 'docs/results'
HERE = RESULTS / '2026-12-12-a100-switching-load'
V3 = RESULTS / '2026-12-02-controller-v3-a100'
CAL = RESULTS / '2026-11-30-cross-gpu/evidence/calibration-a100.json'
LENGTHS = PIPELINE / 'tcr_results/main/lengths_v2.json'
OLD_PANEL = RESULTS / '2026-11-16-representative-cohort-4080/cohort/plan.json'
SEEDS = (20262411, 20262412, 20262413)
SCHEDULES = ('square', 'square-contended-first')
FIXED = ((1, 0), (4, 0), (1, 2048))
POLICY = 'kv-switch'
WINDOW, PHASE, WARMUP, PANEL = 600, 300, 60, 220
DRAWS = 10000
CLOUD = '/opt/latte/inputs/a100-switching'


def prior_l40s_ids():
    """Use identities only, from the published non-MATH-500 serving campaigns at the study baseline."""
    reports = sorted(p for d in RESULTS.glob('2026-12-*') if d.name[:10] <= '2026-12-09'
                     for p in d.rglob('*') if p.name in ('targets.csv', 'targets.csv.gz',
                                                        'across-session-targets.csv', 'grades.csv.gz'))
    ids, hashes = set(), {}
    for p in reports:
        with (gzip.open if p.suffix == '.gz' else open)(p, 'rt', newline='') as f:
            ids.update(r['question'] for r in csv.DictReader(f))
        hashes[str(p.relative_to(RESULTS))] = sha(p)
    return ids, hashes


def prepare(dest, source, assets, prompts):
    from cache_budget_sweep import render_questions
    from prepare_queued_midpoint import cohort, SOURCE_SHA
    old = read(OLD_PANEL)
    calibration = read(CAL)
    if sha(source) != SOURCE_SHA or sha(prompts) != old['prompts_sha256']:
        raise ValueError('Source or background prompt checksum differs from the earlier studies')
    if sha(CAL) != read(V3 / 'protocol/freeze.json')['calibration_sha256']:
        raise ValueError('A100 calibration checksum differs')
    rows = [json.loads(line) for line in source.read_text().splitlines()]
    math500 = read(assets / 'math500.json')
    ids, prior_tables = prior_l40s_ids()
    chosen, panels, eligible = cohort(rows, math500, len(SEEDS), 20262410, PANEL)
    full_prompts = read(prompts)
    questions, _ = render_questions(chosen, math500, full_prompts, assets)
    by_id = {r['id']: r for r in questions}
    gold = {r['id']: r['answer'] for r in chosen}
    old_ids = {q['id'] for q in old['questions']}
    bg = [q for q in full_prompts if q['id'] not in old_ids]
    if len(by_id) != PANEL * len(SEEDS) or by_id.keys() & {r['unique_id'] for r in math500} or len(bg) != 350:
        raise ValueError('Unexpected target or background panel')
    policies = [p for p in read(V3 / 'protocol/policies.json') if p['name'] == POLICY]
    if len(policies) != 1:
        raise ValueError('Expected one frozen kv-switch')
    rates = {k: calibration[k + '_rate_rps'] for k in ('light', 'contended')}
    target_fraction = PANEL / WINDOW / rates['contended']
    duration = PANEL / (target_fraction * rates['contended'])
    budget = calibration['reference_budget']
    lengths = read(LENGTHS)[str(budget)]
    registration = dict(baseline='c0b4ddd53c9c46f46f0e7193169491a6e07044bd', design_sha256=sha(HERE/'design.md'),
                        calibration_sha256=sha(CAL), original_policies_sha256=sha(V3/'protocol/policies.json'),
                        source_sha256=sha(source), original_prompts_sha256=sha(prompts),
                        math500_sha256=sha(assets/'math500.json'), prior_table_hashes=prior_tables,
                        prior_l40s_question_overlap=[len(set(panel) & ids) for panel in panels],
                        eligible_questions=eligible, selection_seed=20262410, seeds=SEEDS,
                        deadlines_s=calibration['latency_targets_s'], rates=rates, target_fraction=target_fraction,
                        window_s=duration, fixed_actions=FIXED, policy=policies[0], blocks={})
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp) / 'inputs'
        out.mkdir()
        shutil.copyfile(CAL, out/'calibration.json')
        shutil.copyfile(LENGTHS, out/'lengths.json')
        write(out/'background.json', bg)
        write(out/'policies.json', policies)
        for seed, panel in zip(SEEDS, panels, strict=True):
            selected = [by_id[q] for q in panel]
            plan = dict(model=old['model'], revision=old['revision'], questions=selected,
                        seed=seed, vote_rule=old['vote_rule'])
            write(out/f'plan-{seed}.json', plan)
            write(out/f'gold-{seed}.json', {q:gold[q] for q in panel})
            for name in SCHEDULES:
                # The serving CLI parses times as floats, including whole seconds in the trace JSON.
                phases = schedule_phases(name, rates, float(WARMUP), duration, float(PHASE))
                trace = make_trace(selected, bg, lengths, budget, seed, None, float(WARMUP), duration, phases)
                order = cell_order([*FIXED, POLICY], f'{seed}:{name}:order')
                registration['blocks'][f'seed-{seed}-{name}'] = dict(trace=digest(trace), order=digest(order))
            args = run_args(seed, SCHEDULES, target_fraction, f'{CLOUD}/policies.json',
                            [f'{n}:{budget}' for n, budget in FIXED])
            (out/f'matched-{seed}.args').write_text('\n'.join(args)+'\n')
        write(out/'registration.json', registration)
        write(out/'SHA256.json', {p.name:sha(p) for p in sorted(out.iterdir())})
        verify_bundle(out)
        out.rename(dest)
    print(f'Froze {len(by_id)} targets and {len(registration["blocks"])} matched blocks in {dest}')


def run_args(seed, schedules, target_fraction, policy_file, actions):
    return ['--plan', f'{CLOUD}/plan-{seed}.json', '--prompts', f'{CLOUD}/background.json',
            '--lengths', f'{CLOUD}/lengths.json', '--calibration', f'{CLOUD}/calibration.json',
            '--policies', policy_file, '--actions', *actions, '--seeds', str(seed),
            '--schedules', *schedules, '--phase-s', str(PHASE), '--warmup', str(WARMUP),
            '--target-fraction', repr(target_fraction), '--deadline-scope', 'block']


def registration_for(inputs):
    verify_bundle(inputs)
    registration = read(inputs/'registration.json')
    if (sha(HERE/'design.md') != registration['design_sha256']
            or sha(inputs/'calibration.json') != sha(CAL)
            or sha(V3/'protocol/policies.json') != registration['original_policies_sha256']
            or read(inputs/'policies.json') != [registration['policy']]
            or registration['policy'] not in read(V3/'protocol/policies.json')
            or tuple(registration['seeds']) != SEEDS or registration['fixed_actions'] != [list(a) for a in FIXED]
            or KV_MEAN_WINDOW_S != read(V3/'protocol/freeze.json')['kv_mean_window_s']):
        raise ValueError('Inputs differ from the registered A100 protocol')
    return registration


def validate_block(run, block, sealed, questions):
    trace = read(run/block/'trace.json')
    if digest(trace) != sealed['trace'] or digest(read(run/block/'order.json')) != sealed['order']:
        raise ValueError(f'{block} trace or cell order differs from registration')
    targets = [e for e in trace['events'] if e['stream'] == 'target' and e['measured']]
    counts = Counter(e['phase_rate'] for e in targets)
    if (counts != {'light': PANEL//2, 'contended': PANEL//2}
            or {e['question_id'] for e in targets} != questions or len(questions) != PANEL):
        raise ValueError(f'{block} has a different offered population')
    return {e['question_id']: e for e in targets}


def collect(inputs, runs):
    """Verify the plans, traces, orders, placement and complete question pairs before inference."""
    registration = registration_for(inputs)
    calibration = read(inputs/'calibration.json')
    hardware = calibration['hardware_user_supplied']
    hardware_keys = ('gpu_count', 'gpu_model', 'model', 'model_revision', 'tokenizer_revision',
                     'vllm_version', 'kv_cache_tokens', 'prefix_caching_enabled', 'server_command')
    scores, cells, switches, power = {}, [], {}, {}
    for seed in SEEDS:
        run = runs/f'a100-switch-{seed}-matched'
        manifest = read(run/'manifest.json')
        expected = {f'seed-{seed}-{s}' for s in SCHEDULES}
        plan = read(inputs/f'plan-{seed}.json')
        ids = {q['id'] for q in plan['questions']}
        hw = manifest['hardware_user_supplied']
        if (set(manifest['completed']) != expected or manifest['status'] != 'complete'
                or any(hw.get(k) != hardware[k] for k in hardware_keys)
                or manifest['plan_sha256'] != digest(plan) or manifest['calibration_sha256'] != digest(calibration)
                or manifest['lengths_sha256'] != digest(read(inputs/'lengths.json'))
                or manifest['policies'] != [registration['policy']]
                or manifest['latency_targets_s'] != registration['deadlines_s']):
            raise ValueError(f'Incomplete or mismatched A100 run {seed}')
        offers = {}
        for schedule in SCHEDULES:
            block = f'seed-{seed}-{schedule}'
            offers[schedule] = validate_block(run, block, registration['blocks'][block], ids)
            switches[seed, schedule] = []
        summary = read(run/'summary.json')
        for schedule in SCHEDULES:
            arms = [c['policy'] or (c['n'], c['budget']) for c in summary['cells']
                    if c['seed'] == seed and c['rate'] == schedule]
            if (arms.count((0, 0)) < 1 or
                    Counter(a for a in arms if a != (0, 0)) != Counter([*FIXED, POLICY])):
                raise ValueError(f'Incomplete or duplicate cell for {seed} {schedule}')
        cells.extend(summary['cells'])
        power[seed] = summary['power_check']
        with (run/'scored.jsonl').open() as f:
            for line in f:
                r = json.loads(line)
                action = r['policy'] or (r['n'],r['budget'])
                key = (r['rate'], seed, r['question'], action)
                if (action not in (*FIXED, POLICY) or key in scores or r['question'] not in ids
                        or r['seed'] != seed or r['rate'] not in SCHEDULES):
                    raise ValueError('Duplicate or unexpected target')
                offer = offers[r['rate']][r['question']]
                if r['phase_rate'] != offer['phase_rate'] or r['correct_loose'] not in (0, 1):
                    raise ValueError('Scored target disagrees with its offer or deadline grade')
                scores[key] = r['correct_loose']
                if action == POLICY:
                    switches[seed, r['rate']].append(dict(r, at_s=offer['at_s']))
        for name in SCHEDULES:
            for action in (*FIXED, POLICY):
                if any((name, seed, q, action) not in scores for q in ids):
                    raise ValueError(f'Missing targets for {seed}, {name}, {action}')
    return scores, cells, switches, power


def contrasts(scores):
    """Paired bootstrap within each disjoint panel, keeping every original offered target."""
    import numpy as np
    rng = np.random.default_rng(20262414)
    results = {}
    for schedule in SCHEDULES:
        panels = []
        for seed in SEEDS:
            questions = sorted(q for name,s,q,a in scores if (name,s,a)==(schedule,seed,POLICY))
            panels.append(np.array([[scores[schedule,seed,q,POLICY]-scores[schedule,seed,q,a]
                                     for a in FIXED] for q in questions]))
        means = np.array([p.mean(axis=0) for p in panels])
        draws = np.zeros((DRAWS,len(FIXED)))
        for panel in panels:
            for start in range(0, DRAWS, 200):
                sample = draws[start:start+200]
                sample += panel[rng.integers(len(panel),size=(len(sample),len(panel)))].mean(axis=1)
        lo, hi = np.quantile(draws/len(panels), [.025,.975],axis=0)
        results[schedule] = {f'{n}:{b}':dict(difference=float(means[:,i].mean()), ci95=[float(lo[i]),float(hi[i])],
                                              by_seed=means[:,i].tolist()) for i,(n,b) in enumerate(FIXED)}
    return results


def transition_summary(rows, deadline):
    boundary = WARMUP + PHASE
    expected = '1:0' if rows[0]['rate'] == 'square' else '1:2048'
    groups = {}
    first = None
    for r in sorted(rows, key=lambda r: r['at_s']):
        offset = r['at_s'] - boundary
        period = ('before' if offset < -KV_MEAN_WINDOW_S else 'last_60s_before' if offset < 0
                  else 'first_60s_after' if offset < KV_MEAN_WINDOW_S else 'after_first_60s')
        tally = groups.setdefault(period, Counter())
        tally['offered'] += 1
        tally['deep'] += r['chosen'] == '1:2048'
        tally['choice_unobserved'] += r['chosen'] is None
        tally['timely_correct'] += r['correct_loose']
        tally['eventual_correct_but_late'] += r['correct'] - r['correct_loose']
        tally['completed_after_deadline'] += r['status'] in ('completed','no_answer') and r['latency_s'] > deadline
        tally['transport_failure'] += r['status'] not in ('completed','no_answer')
        if offset >= 0 and r['chosen'] == expected and first is None:
            first = offset
    return dict(expected_post_transition_action=expected,
                first_offer_with_expected_action_s_after_transition=first, periods=groups)


def blind_replay(inputs, output, switches):
    """Prepare the existing blind quota policy from observed choices alone, before replay."""
    registration = read(inputs/'registration.json')
    plans = {}
    for (seed, schedule), rows in sorted(switches.items()):
        name = f'seed-{seed}-{schedule}'
        counts = Counter(r['chosen'] for r in rows)
        if set(counts) - {'1:0','1:2048'}:
            plans[name] = dict(state='choice unobserved; exact quota unavailable')
            continue
        count = counts['1:2048']
        if count in (0, len(rows)):
            plans[name] = dict(state='identical allocation for every permutation', deep=count)
            continue
        policy = dict(name='blind-kv-switch', kind='quota', mode='blind',
                      standard='1:0', limited='1:2048', limited_count=count)
        questions = [r['question'] for r in rows]
        assigned = Quota(policy).for_cell(questions, seed)
        deep = sorted(q for q in questions if assigned.choose(None,seed,q)[0] == (1,2048))
        if len(deep) != count:
            raise ValueError('Blind allocation has a different action count')
        dest = output/name
        dest.mkdir(parents=True, exist_ok=True)
        write(dest/'policies.json', [policy])
        cloud_policy = f'{CLOUD}/blind/{name}/policies.json'
        args = run_args(seed, [schedule], registration['target_fraction'], cloud_policy, [])
        (dest/'matched.args').write_text('\n'.join(args)+'\n')
        plans[name] = dict(state='ready', deep=count, deep_question_ids=deep,
                           expected_trace=registration['blocks'][name]['trace'], policy_sha256=sha(dest/'policies.json'),
                           args_sha256=sha(dest/'matched.args'))
    return plans


def decide(inputs, runs, output):
    from matched_real_answers import main as matched
    for seed in SEEDS:
        run = runs/f'a100-switch-{seed}-matched'
        if not (run/'manifest.json').exists():
            raise FileNotFoundError(run/'manifest.json')
    verify_bundle(inputs)
    for seed in SEEDS:
        run = runs/f'a100-switch-{seed}-matched'
        matched(['score','--out',str(run),'--gold',str(inputs/f'gold-{seed}.json')])
    scores, cells, switches, power = collect(inputs, runs)
    gaps = contrasts(scores)
    passed = all(g['ci95'][0]>0 for results in gaps.values() for g in results.values())
    wall = {}
    for r in cells:
        if r['n']==0:
            continue
        key=(r['rate'],r['policy'] or f"{r['n']}:{r['budget']}")
        s = wall.setdefault(key, dict(offered=0, timely=0, gpu_s=0., blocks=[]))
        s['offered'] += r['target_jobs']
        s['timely'] += r['target_correct_loose']
        s['gpu_s'] += r['target_gpu_s']
        s['blocks'].append(dict(seed=r['seed'], completed_background_p95_s=r['background_p95_s'],
                                background_offers=r['background_jobs'], background_within_loose=r['background_within_loose'],
                                preemptions=r['preemptions'], gpu_power_w=r['gpu_power_mean_w']))
    secondary = [dict(schedule=k[0],action=k[1],**v,timely_per_attributed_gpu_s=v['timely']/v['gpu_s']
                      if v['gpu_s']>0 else None) for k,v in sorted(wall.items())]
    decision = dict(passed=passed, registration_sha256=sha(inputs/'registration.json'), differences=gaps,
                    secondary=secondary, power_check_by_seed=power,
                    transitions={f'seed-{s}-{order}':transition_summary(rows, max(read(CAL)['latency_targets_s']))
                                 for (s, order), rows in sorted(switches.items())})
    if passed:
        decision['blind_replays'] = blind_replay(inputs, output.parent/'blind', switches)
    write(output,decision)
    print(json.dumps(decision,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    p = subs.add_parser('prepare')
    for name in ('out','source','assets','prompts'):
        p.add_argument('--'+name,type=Path,required=True)
    p = subs.add_parser('decide')
    for name in ('inputs','runs','output'):
        p.add_argument('--'+name,type=Path,required=True)
    a = parser.parse_args()
    if a.command == 'prepare':
        prepare(a.out,a.source,a.assets,a.prompts)
    else:
        decide(a.inputs,a.runs,a.output)
