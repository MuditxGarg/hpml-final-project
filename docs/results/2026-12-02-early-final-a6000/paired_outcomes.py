"""Draw the pilot's paired contrasts and describe matched standard/early-final outcomes."""
import csv
import hashlib
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[2] / 'cluster'))
from analyze_routing_shares import estimate_equal_share
from controller_report import gap


def equal_share_check(out, scored):
    """Replay the exact selected variants and compare with uniform selection at the same share."""
    by_job = {(r['seed'], r['question'], r['policy'] or '1:0'): r for r in scored}
    seeds = sorted({r['seed'] for r in scored})
    questions = sorted({r['question'] for r in scored})
    if len(by_job) != len(scored) or len(scored) != len(questions) * len(seeds) * 4:
        raise ValueError('The two fixed strategies and both routers require complete paired data')
    results = {}
    for router in ('load-aware-early-final', 'mix-early-final'):
        data = []
        for seed in seeds:
            pairs = [[by_job[seed, q, name] for q in questions] for name in ('1:0', 'fixed-early-final', router)]
            live = pairs[-1]
            phases = [r['phase_rate'] for r in live]
            for measurements in zip(*pairs):
                if any(r['phase'] != measurements[0]['phase'] or r['job'] != 1 for r in measurements):
                    raise ValueError('Routed and fixed measurements disagree on the arrivals')
            if any(r['chosen'] is None for r in live):
                return ['Some routing decisions were unavailable for the equal-share replay.']
            if any(r['chosen'] not in ('1:0', '1:0+final@1024') for r in live):
                raise ValueError('Unexpected action in the early-final comparison')
            choices = [r['chosen'] == '1:0+final@1024' for r in live]
            measurements = [np.asarray([[r['correct_loose'], r['gpu_s']] for r in group]) for group in pairs]
            data.append((np.asarray(phases), np.asarray(choices), *measurements))
        estimates = estimate_equal_share(data, len(questions))
        if estimates is None:
            return ['A zero attributed cost prevented the equal-share replay.']
        totals, gaps = estimates
        results[router] = dict(totals=totals, replay_minus=gaps)
    result = dict(questions=len(questions), seeds=seeds, comparisons=results,
                  scored_sha256=hashlib.sha256((out/'scored.jsonl').read_bytes()).hexdigest(),
                  method='Exploratory after both serving seeds. Replay observed choices in the two fixed cells. Compare to the expected totals '
                         'from assigning the same number of early-final offers uniformly per seed or per seed and arrival rate. '
                         'The 2,000 paired question resamples preserve serving repeats and recompute shares. The comparison with live service '
                         'measures sensitivity to generation and server interference.')
    (out/'equal-share-replay.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    def interval(gap):
        lo, hi = gap['efficiency_ci95']
        return f'{gap["efficiency"]:+.3f} [{lo:+.3f}, {hi:+.3f}]'
    routed = results['load-aware-early-final']['replay_minus']
    blind = results['mix-early-final']['replay_minus']
    return ['Replaying the load-aware choices in fixed cells yielded an efficiency difference of '
            f'{interval(routed["uniform"])} versus uniformly assigning the same early-final share within each seed. '
            f'Matching the share separately within light and contended arrivals gave {interval(routed["within_phase"])}. '
            f'Replay minus directly measured efficiency was {interval(routed["controller_live"])} for load-aware routing '
            f'and {interval(blind["controller_live"])} for the load-blind mixture. These exploratory intervals hold the observed '
            'questions and serving environment as the reference. [Equal-share calculation](equal-share-replay.json)']


def arrival_phase_table(out, stages, result):
    """Describe decisions and outcomes by the background rate when each target arrived."""
    scored = [json.loads(line) for line in (out / 'scored.jsonl').read_text().splitlines()]
    stage = {(int(r['seed']), r['question'], r['condition']): r for r in stages}
    if len(stage) != len(stages) or len(scored) != len(stage):
        raise ValueError('Stage and scoring records do not form one row per target')
    groups = {}
    for row in scored:
        name = row['policy'] or f'{row["n"]}:{row["budget"]}'
        key = (row['seed'], row['question'], name)
        matched = stage.pop(key)
        if matched['phase'] != row['phase'] or row['phase_rate'] not in ('light', 'contended'):
            raise ValueError('Scored and stage records disagree on the arrival phase')
        group = groups.setdefault((row['phase_rate'], name), dict(
            jobs=0, assigned_early=0, second_stages=0, timely=0, gpu_s=0., no_fresh_signal=0))
        group['jobs'] += 1
        group['assigned_early'] += row['chosen'] == '1:0+final@1024'
        group['second_stages'] += matched['second_stage'] == 'True'
        group['timely'] += row['correct_loose']
        group['gpu_s'] += row['gpu_s']
        group['no_fresh_signal'] += row['policy_reason'] == 'no fresh signal'
    table = []
    lines = ['## Choices as the load changed', '',
             '| Background rate at arrival | Strategy | Early final assigned / targets | Second stages | Timely correct | Timely / attributed GPU-s |',
             '|---|---|---:|---:|---:|---:|']
    for phase in ('light', 'contended'):
        for name, label in [('1:0', 'Standard cheap'), ('fixed-early-final', 'Fixed early final'),
                            ('load-aware-early-final', 'Load-aware'), ('mix-early-final', 'Load-blind')]:
            g = groups[phase, name]
            efficiency = g['timely'] / g['gpu_s'] if g['gpu_s'] else None
            table.append(dict(phase=phase, condition=name, **g, efficiency=efficiency))
            efficiency_text = f'{efficiency:.3f}' if efficiency is not None else 'unavailable'
            lines.append(f'| {phase.capitalize()} | {label} | {g["assigned_early"]}/{g["jobs"]} | '
                         f'{g["second_stages"]} | {g["timely"]} | {efficiency_text} |')
    for name, total in result['conditions'].items():
        for field in ('jobs', 'timely', 'assigned_early', 'second_stages'):
            if sum(groups[phase, name][field] for phase in ('light', 'contended')) != total[field]:
                raise ValueError(f'Phase totals disagree with {name} {field}')
    with (out / 'routing-by-phase.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    stale = sum(r['no_fresh_signal'] for r in table if r['condition'] == 'load-aware-early-final')
    lines += ['', f'The load-aware policy fell back because a fresh load reading was unavailable on {stale} targets. '
              'It reads queue length and KV-cache occupancy at arrival. Work from earlier phases can still be running. '
              'These phase comparisons are descriptive. [Phase counts and costs](routing-by-phase.csv)']
    lines += ['', *equal_share_check(out, scored)]
    return lines


def summarize(out):
    summary = json.loads((out / 'summary.json').read_text())
    result = json.loads((out / 'result.json').read_text())
    with (out / 'target-stages.csv').open() as f:
        data = list(csv.DictReader(f))
    key = lambda r: (r['seed'], r['question'])
    standard = {key(r): r for r in data if r['condition'] == '1:0'}
    fixed = {key(r): r for r in data if r['condition'] == 'fixed-early-final'}
    if fixed.keys() != standard.keys() or len(fixed) != result['conditions']['1:0']['jobs']:
        raise ValueError('Incomplete paired standard and fixed-early-final measurements')
    counts = []
    for group, keys in [('All pairs', list(fixed)), ('Second stage requested', [k for k in fixed if fixed[k]['second_stage'] == 'True']),
                        ('Single stage', [k for k in fixed if fixed[k]['second_stage'] != 'True'])]:
        answers = {k: (int(standard[k]['correct_loose']), int(fixed[k]['correct_loose'])) for k in keys}
        counts.append(dict(group=group, jobs=len(keys), both=sum(v == (1, 1) for v in answers.values()),
                           standard_only=sum(v == (1, 0) for v in answers.values()),
                           early_only=sum(v == (0, 1) for v in answers.values()), neither=sum(v == (0, 0) for v in answers.values()),
                           standard_tokens=sum(int(standard[k]['tokens']) for k in keys),
                           early_tokens=sum(int(fixed[k]['tokens']) for k in keys)))
    aggregate = counts[0]
    if aggregate['early_only'] - aggregate['standard_only'] != result['conditions']['fixed-early-final']['timely'] - result['conditions']['1:0']['timely']:
        raise ValueError('Paired counts disagree with directly measured totals')
    with (out / 'paired-outcomes.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(aggregate))
        writer.writeheader()
        writer.writerows(counts)

    conditions = [('fixed-early-final', 'Always early final'), ('load-aware-early-final', 'Load-aware early final'),
                  ('mix-early-final', 'Load-blind mixture')]
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.1), sharey=True, layout='constrained')
    for i, (metric, factor, title) in enumerate([
            ('correct_within_loose_per_gpu_s', 1, 'Correct on time per attributed GPU-second'),
            ('correct_within_loose', 100, 'Timely-correct fraction (percentage points)')]):
        ax = axes[i]
        ax.axvline(0, color='#4a4a4a', linewidth=1)
        if i == 1:
            ax.axvline(-5, color='#a64a20', linestyle='--', linewidth=1.2, label='Five-point quality guard')
            ax.legend(loc='lower left', fontsize=8)
        for j, (condition, label) in enumerate(conditions):
            comparison = gap(summary, condition, '1:0', metric)
            value = factor * comparison['value']
            low, high = [factor*x for x in comparison['ci95']]
            color = '#006e74' if j == 0 else '#536477'
            ax.plot([low, high], [j, j], '|-', markersize=9, color=color, linewidth=1.8)
            ax.plot(value, j, 'o', color=color, markersize=6)
        ax.set_xlabel(title)
        ax.set_yticks(range(len(conditions)), [label for _, label in conditions])
        ax.set_ylim(2.85, -.55)
        ax.spines[['top', 'right']].set_visible(False)
        ax.grid(axis='x', alpha=.16)
        ax.margins(x=.15)
    fig.suptitle('Paired differences from standard cheap inference', fontsize=14)
    fig.supxlabel(f'{result["questions"]} questions, {len(result["seeds"])} serving seeds. Intervals resample questions with their serving repeats.', fontsize=9)
    (out / 'figures').mkdir(exist_ok=True)
    for ext in ('png', 'pdf'):
        fig.savefig(out / 'figures' / ('paired-outcomes.' + ext), dpi=180)
    plt.close(fig)
    lines = ['## Matched answers', '',
             'Each row pairs the two fixed strategies on the same question and serving seed. The second-stage groups use the trigger observed in the early-final cell. '
             'They describe observed pairs in two live workloads.', '',
             '| Pairs | Jobs | Both timely and correct | Standard only | Early final only | Neither | Standard tokens | Early-final tokens |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    for c in counts:
        lines.append(f'| {c["group"]} | {c["jobs"]} | {c["both"]} | {c["standard_only"]} | {c["early_only"]} | {c["neither"]} | {c["standard_tokens"]:,} | {c["early_tokens"]:,} |')
    long_standard = [r for r in standard.values() if int(r['tokens']) >= 1024]
    tail_tokens = sum(int(r['tokens']) - 1024 for r in long_standard)
    if aggregate['standard_tokens']:
        tail_share = tail_tokens / aggregate['standard_tokens']
        lines += ['', f'Standard cheap reached 1,024 tokens on {len(long_standard)}/{len(standard)} target requests. '
                  f'The remaining {tail_tokens:,} tokens represented {tail_share:.1%} of its output, compared with '
                  '26.6% in the development cohort that motivated this cutoff. [Development measurements](design.md)']
    positions = [1 + int(c['cell'].split('-')[1]) for c in summary.get('cells', []) if c.get('policy') == 'fixed-early-final']
    if positions:
        order = ('Fixed early final ran first in every completed seed block.' if all(n == 1 for n in positions)
                 else 'The fixed early-final positions across seed blocks were ' + ', '.join(map(str, positions)) + '.')
        lines += ['', order + ' Each cell had a 60-second background warm-up on the shared server. '
                  'Additional counterbalanced orders would help assess sensitivity to cache and run order.']
    lines += ['', '![Paired efficiency and quality differences](figures/paired-outcomes.png)', '',
              '[Figure PDF](figures/paired-outcomes.pdf) · [Paired counts](paired-outcomes.csv) · [Figure source](paired_outcomes.py)']
    lines += ['', *arrival_phase_table(out, data, result)]
    screen_path = out / 'development-box-stop.json'
    if screen_path.exists():
        screen = json.loads(screen_path.read_text())
        lines += ['', '## Stopping at the first boxed answer', '',
                  f'On the original {screen["cohort"]}-question development cohort, stopping immediately after the first usable '
                  f'boxed answer would have removed {screen["trailing_tokens"]:,} of {screen["retokenized_tokens"]:,} '
                  f're-tokenized output tokens ({screen["trailing_fraction"]:.2%}). The symbolic grade changed on '
                  f'{screen["gains"] + screen["losses"]} questions. This retrospective CPU calculation estimates token savings. '
                  'It provides little reason to spend GPU time implementing first-box stopping for this workload. '
                  '[Per-question calculation](development-box-stop.json) · [Screen source](screen_box_stop.py)']
    if (out/'FOLLOWUP.md').exists():
        lines += ['', '[Recorded-prefix comparison and next experiment](FOLLOWUP.md) · [GPU and CPU job accounting](session-accounting.json)']
    report = out / 'README.md'
    before, separator, follow_up = report.read_text().partition('\n## Independent cohort check\n')
    main = before.split('\n## Matched answers\n', 1)[0].rstrip()
    report.write_text(main + '\n\n' + '\n'.join(lines) + '\n' + separator + follow_up)


if __name__ == '__main__':
    summarize(OUT)
