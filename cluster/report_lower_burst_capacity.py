"""Audit both lower-rate repetitions and apply the prospective confirmation rule."""
import argparse
from collections import defaultdict
import math
from pathlib import Path
import shutil
from xml.etree import ElementTree

from controller_report import save_csv
from controller_study import read, sha, write
from lower_burst_capacity import RATES
from publish_capacity_confirmation import accounting, number
from report_admission_pacing import report
from report_capacity_confirmation import diagnostic_files, read_csv, write_gzip
from report_long_burst_capacity import summarize
from verify_admission_pacing import verify
from verify_lower_burst_inputs import verify_inputs


def eligible_rates(conditions):
    by_key = {(r['load'], r['repetition']): r for r in conditions if r['family'] == 'original'}
    expected = {(rate, rep) for rate in RATES for rep in (1, 2)}
    if set(by_key) != expected or len(conditions) != 4 or any(r['intervals'] != 48 for r in by_key.values()):
        raise ValueError('Screening requires each rate at all 48 intervals in both repetitions')
    return [rate for rate in RATES if all(by_key[rate, rep]['passed'] == 48 for rep in (1, 2))]


def audit_lane(root, lane, data, receipts, hashes):
    name = lane['lane']
    path = root / name
    spec = read(path / 'study.json')
    out = path / 'audit'
    report(spec, out)
    verify(spec, out)
    receipts[name] = read(out / 'verification.json')
    for sources in read(out / 'raw-sources.json')['cells'].values():
        hashes.update({str(Path(name) / key): value for key, value in sources.items()})
    prefix = {k: lane[k] for k in ('family', 'excerpt', 'repetition', 'lane')}
    cells = read_csv(out / 'cells.csv')
    if [r['load'] for r in cells] != lane['order'] or len({(c['job'], c['uuid']) for c in cells}) != 1:
        raise ValueError(f'Wrong rate order or GPU pairing in {name}')
    for key, file in [('cells', 'cells.csv'), ('intervals', 'quarters.csv'), ('targets', 'targets.csv'),
                      ('timings', 'request-timing.csv.gz')]:
        records = cells if key == 'cells' else read_csv(out / file)
        data[key].extend(dict(prefix, **r) for r in records)
    protocol = read(path / 'inputs/protocol.json')
    for block in protocol['blocks']:
        signal = diagnostic_files(root, name, protocol, block, hashes, [], [], [])
        data['signals'].append({**prefix, **signal})


def conditions_for(family, rep, rates, data, deadline):
    selected = {key: [r for r in data[key] if (r['family'], r['repetition']) == (family, rep)]
                for key in ('intervals', 'cells', 'timings', 'targets')}
    return [dict(family=family, repetition=rep, **summarize(rate, selected['intervals'], selected['cells'],
                selected['timings'], selected['targets'], deadline)) for rate in rates]


def chart(output, cells, eligible, deadline):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    families = ['original', 'fresh'] if eligible else ['original']
    fig, axes = plt.subplots(1, len(families), figsize=(5.3 * len(families), 4), sharey=True,
                             layout='constrained', squeeze=False)
    inf_height = max([deadline, *[float(c['maximum_p95_s']) for c in cells if c['maximum_p95_s']]]) + 1
    for ax, family in zip(axes.flat, families):
        for rate, color in (('r600', '#1b698d'), ('r650', '#b05a28')):
            for rep, marker in ((1, 'o'), (2, 'x')):
                rows = sorted((c for c in cells if c['family'] == family and c['load'] == rate and c['repetition'] == rep),
                              key=lambda c: c['excerpt'])
                if not rows:
                    continue
                offset = (-.12 if rate == 'r600' else .12) + ((rep-1.5)*.07 if family == 'original' else 0)
                name = f'{int(rate[1:])/100:.2f} requests/s'
                if family == 'original':
                    name += f', repeat {rep}'
                for j, c in enumerate(rows):
                    value = float(c['maximum_p95_s'] or 'inf')
                    pos = c['excerpt'] + offset
                    if math.isfinite(value):
                        ax.plot(pos, value, marker=marker, color=color, linestyle='none',
                                markersize=7, label=name if j == 0 else None)
                    else:
                        ax.text(pos, inf_height, '∞', ha='center', color=color)
        ax.axhline(deadline, linestyle='--', color='#454545', linewidth=1, label='24.75 s deadline')
        ax.set_title('Original excerpts' if family == 'original' else 'Held-out excerpts', loc='left')
        ax.set_xticks([1, 2, 3, 4])
        ax.set_xlim(.65, 4.35)
        ax.set_xlabel('Excerpt')
        ax.grid(axis='y', alpha=.22)
        ax.spines[['top', 'right']].set_visible(False)
        ax.legend(fontsize=8, frameon=False)
    axes.flat[0].set_ylabel('Worst 50-second background p95 (s)')
    fig.savefig(output / 'capacity.png', dpi=160)
    plt.close(fig)


def write_report(out, conditions, decision, signals, tests, usage):
    confirmed = decision['confirmed']
    if confirmed:
        result = ' and '.join(f'{int(r[1:])/100:.2f}' for r in confirmed)
        verdict = f'**{result} reference requests/s passed** all 48 intervals in each original repetition and all 48 intervals on four held-out burst excerpts.'
    elif decision['eligible']:
        verdict = 'Every rate that passed the two original repetitions missed at least one background deadline on the held-out excerpts.'
    else:
        verdict = 'Both rates missed at least one background deadline across the two original repetitions. The registered rule ended the study at screening.'
    lines = ['# Lower L40S serving rates under bursty arrivals', '', verdict, '',
             'All runs used immediate admission and 10% planned MATH work. Each reference peak is the busiest fixed 50-second background-equivalent interval before MATH substitution. The reference means were 4.04 and 4.37 requests/s at peaks of 6.00 and 6.50. Each row below covers four ten-minute excerpts. [Registered design](design.md) · [Workload and orders](protocol.json) · [Input checks](input-check.json)', '',
             '| Excerpts | Repetition | Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Deadline margin (s) | Timely background | Timely correct MATH | Timely deliveries/s |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for c in conditions:
        margin = f"{c['margin_s']:+.2f}" if c['margin_s'] is not None else '−∞'
        family = 'Original' if c['family'] == 'original' else 'Held-out'
        lines.append(f"| {family} | {c['repetition']} | {c['reference_peak_rps']:.2f} | {c['passed']}/48 | {number(c['worst_p95_s'])} | {margin} | {c['timely_background']:,}/{c['background_offers']:,} | {c['timely']:,}/{c['target_offers']:,} | {c['timely_per_s']:.3f} |")
    lines.extend(['', '![Worst interval p95 in each excerpt and repetition against the background deadline](capacity.png)', '',
            'The repeated original runs used identical trace files and reversed the rate order. The held-out traces were selected and frozen before serving began. Each held-out workload reused the full ordered payload sequence from its corresponding original rate and changed its arrival times. [Source arrivals](source-arrivals.csv.gz) · [Wang et al., BurstGPT dataset, CC BY 4.0](https://github.com/HPMLL/BurstGPT/tree/d895a53bb7b8ec137d0d2fe203b335835a78c10a)', '',
            f"The audit verified {decision['measured_offers']:,} measured offers and {decision['intervals']} original-offer interval p95s over {decision['runs']} fresh server starts. "
            f"The generation counter met the ten-second active-pause criterion in {sum(s['observed_recurrence'] for s in signals)} runs. "
            f"Telemetry had {sum(s['gaps_over_2_5s'] for s in signals)} sampling gaps longer than 2.5 seconds. "
            '[Per-run totals](cells.csv) · [Interval latency and queue time](intervals.csv) · [Generation counters](generation-progress.csv)', '',
            f'All {tests} CPU tests passed. The GPU allocations used {usage["gpu_hours"]:.2f} L40S GPU-hours. '
            '[CPU tests](cpu-tests.xml) · [Slurm accounting](accounting.json) · [Audit and raw file hashes](verification.json)', '',
            'Recompute interval results from the recorded request timings, including dispatch delay and any failed background offers. The archive preserves raw answer text for regrading. '
            '[Request timings](request-timing.csv.gz) · [Target grades](targets.csv.gz) · [Condition totals](conditions.csv) · [Decision](decision.json)', '',
            '[Prior 7.00 and 7.12 results](../2026-12-05-long-burst-capacity/INTERPRETATION.md) · [Workload generation](../../../cluster/lower_burst_capacity.py) · [Independent input check](../../../cluster/verify_lower_burst_inputs.py) · [Report code](../../../cluster/report_lower_burst_capacity.py)'])
    (out / 'README.md').write_text('\n'.join(lines) + '\n')


def finish(study, stage):
    root, dest = Path(study['root']), Path(study['curated_output'])
    registry = read(root / 'protocol.json')
    checks = verify_inputs(study)
    if checks != read(root / 'input-check.json'):
        raise ValueError('Frozen input check changed')
    data, receipts, raw_hashes = defaultdict(list), {}, {}
    for lane in registry['lanes']:
        if lane['family'] == 'original':
            audit_lane(root, lane, data, receipts, raw_hashes)
    limit = registry['deadline_s']
    conditions = [c for rep in (1, 2) for c in conditions_for('original', rep, RATES, data, limit)]
    eligible = eligible_rates(conditions)
    gate = dict(protocol_sha256=checks['protocol_sha256'], runs=len(data['cells']), eligible=eligible,
                intervals=len(data['intervals']), measured_offers=len(data['timings']))
    if (gate['runs'], gate['intervals'], gate['measured_offers']) != (16, 192, sum(checks['primary_offers'].values())):
        raise ValueError('Incomplete primary evidence')
    screen = root / 'screening'
    if stage == 'screen':
        screen.mkdir(exist_ok=True)
        save_csv(screen / 'conditions.csv', conditions)
        write(screen / 'decision.json', gate)
        print('Screening complete.', gate, flush=True)
        return
    if gate != read(screen / 'decision.json'):
        raise ValueError('The independent screening decision changed')
    for lane in registry['lanes']:
        if lane['family'] != 'fresh':
            continue
        if lane['order'][0] in eligible:
            audit_lane(root, lane, data, receipts, raw_hashes)
        elif list((root / lane['lane']).glob('blocks/*/done.json')):
            raise ValueError('An ineligible rate received a confirmation run')
    if eligible:
        conditions.extend(conditions_for('fresh', 1, eligible, data, limit))
    for i in range(1, 5):
        group = [c for c in data['cells'] if c['family'] == 'fresh' and c['excerpt'] == i]
        if group and len({(c['job'], c['uuid']) for c in group}) != 1:
            raise ValueError('Fresh rates within an excerpt require the same GPU allocation')
    confirmed = [c['load'] for c in conditions if c['family'] == 'fresh' and c['passed'] == 48]
    expected = gate['measured_offers'] + sum(checks['conditional_offers'][rate] for rate in eligible)
    if (len(data['timings']) != expected or len(data['signals']) != len(data['cells'])
            or len(data['cells']) != 16 + 4 * len(eligible) or len(data['intervals']) != 12 * len(data['cells'])):
        raise ValueError('Missing offers, generation telemetry or registered cells')
    decision = dict(screening=gate, eligible=eligible, confirmed=confirmed, runs=len(data['cells']),
                    intervals=len(data['intervals']), measured_offers=len(data['timings']))
    out = root / 'verified-results'
    out.mkdir(exist_ok=True)
    write(out / 'decision.json', decision)
    for name, rows in [('conditions', conditions), ('cells', data['cells']), ('intervals', data['intervals']),
                       ('generation-progress', data['signals'])]:
        save_csv(out / (name + '.csv'), rows)
    write_gzip(out / 'targets.csv.gz', data['targets'])
    write_gzip(out / 'request-timing.csv.gz', data['timings'])
    usage = accounting({c['job'] for c in data['cells']})
    if not usage['complete']:
        raise ValueError('Missing completed L40S allocation receipts')
    write(out / 'accounting.json', usage)
    write(out / 'verification.json', dict(status='verified', **decision, archive=root.name,
          registered_sha256=checks['protocol_sha256'], target_offers=len(data['targets']),
          raw_files_sha256=raw_hashes, lanes=receipts))
    suite = ElementTree.parse(root / 'cpu-tests.xml').find('testsuite')
    if suite is None or any(int(suite.get(k)) for k in ('skipped', 'errors', 'failures')):
        raise ValueError('Failed or incomplete CPU suite')
    for name in ('protocol.json', 'source-arrivals.csv.gz', 'input-check.json', 'cpu-tests.xml'):
        shutil.copyfile(root / name, out / name)
    chart(out, data['cells'], eligible, limit)
    write_report(out, conditions, decision, data['signals'], suite.get('tests'), usage)
    for file in sorted(out.iterdir(), key=lambda f: f.name == 'README.md'):
        staged = dest / (file.name + '.part')
        shutil.copyfile(file, staged)
        staged.replace(dest / file.name)
    print('Verified final decision', decision, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('screen', 'final'))
    parser.add_argument('study', type=Path)
    args = parser.parse_args()
    finish(read(args.study), args.stage)
