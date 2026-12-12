"""Audit the four paired midpoint runs and publish their original-offer measurements."""
import argparse
from pathlib import Path
import shutil

from controller_report import save_csv
from controller_study import read, sha, verify_bundle, write
from publish_capacity_confirmation import accounting
from refine_capacity_rate import RATES, SEEDS
from report_admission_pacing import report
from report_capacity_confirmation import diagnostic_files, read_csv, write_gzip
from verify_admission_pacing import verify


def condition(rate, panels, deadline):
    matches = [c for c in panels if c['load'] == rate]
    if len(matches) != 4 or any(c['quarters'] != 4 or c['panels'] != 1 for c in matches):
        raise ValueError(f'Incomplete four-panel comparison for {rate}')
    worst = max(c['max_p95_s'] for c in matches) if all(c['max_p95_s'] is not None for c in matches) else None
    counts = {k:sum(p[k] for p in matches) for k in ('passed', 'quarters', 'timely', 'target_offers',
              'timely_background', 'background_offers', 'transport_failures', 'dropped', 'wall_s')}
    return dict(load=rate, peak_rps=RATES[rate][0]/50, **counts, worst_p95_s=worst,
                margin_s=deadline-worst if worst is not None else None,
                timely_per_s=(counts['timely']+counts['timely_background'])/counts['wall_s'])


def finish(study):
    root, previous, dest = (Path(study[k]) for k in ('root', 'previous', 'curated_output'))
    out = root/'verified-results'
    out.mkdir(exist_ok=True)
    registry = read(root/'protocol.json')
    if (registry['parent_verified_sha256'] != sha(previous/'verified-results/verification.json')
            or registry['design_sha256'] != sha(dest/'design.md') or registry['design_sha256'] != sha(root/'design.md')
            or registry['preparation_sha256'] != sha(root/'preparation.py')
            or [entry['seed'] for entry in registry['lanes']] != list(SEEDS)):
        raise ValueError('The registered experiment or its parent changed')
    tables = {n:[] for n in ('cells.csv','quarters.csv','targets.csv','request-timing.csv.gz')}
    signals, conditions, audits, hashes = [], [], {}, {}
    for index, entry in enumerate(registry['lanes']):
        name, seed = entry['name'], entry['seed']
        lane, old = root/name, previous/f'fresh-{index+1}'/'inputs'
        inp = lane/'inputs'
        verify_bundle(inp)
        spec, protocol, parent = read(lane/'study.json'), read(inp/'protocol.json'), read(old/'protocol.json')
        order = list(RATES) if index in (0,3) else list(reversed(RATES))
        if (entry['input_sha256'] != sha(inp/'SHA256.json') or entry['parent_inputs_sha256'] != sha(old/'SHA256.json')
                or sha(inp/'design.md') != registry['design_sha256'] or entry['order'] != order
                or [b['load'] for b in protocol['blocks']] != order or protocol['seeds'] != [seed]
                or any(protocol[k] != parent[k] for k in ('server_command','cache_tokens','cache_bytes',
                      'target_cost','target_cap','deadline_s','policies'))
                or any(sha(inp/k) != sha(old/k) for k in ('calibration.json','questions.json','gold.json'))):
            raise ValueError(f'Serving inputs or counterbalanced order differ for {name}')
        for b in protocol['blocks']:
            if (b['seed'], b['share'], b['order']) != (seed, 10, ['immediate']):
                raise ValueError(f'Unexpected paired condition in {name}')
            path = inp/'traces'/(b['tag']+'.json')
            frozen = entry['traces'][b['tag']]
            if sha(path) != frozen['sha256'] or frozen['master_counts'] != list(RATES[b['load']])*2:
                raise ValueError(f'Unexpected frozen arrivals for {name}')
        audit = lane/'audit'
        report(spec, audit)
        verify(spec, audit)
        audits[name] = read(audit/'verification.json')
        lane_cells = read_csv(audit/'cells.csv')
        if len(lane_cells) != 2 or len({(r['job'],r['uuid']) for r in lane_cells}) != 1:
            raise ValueError(f'The rates in {name} did not share one GPU allocation')
        if sum(t['measured'] for t in entry['traces'].values()) != audits[name]['original_offers_checked']:
            raise ValueError(f'Incomplete offer coverage for {name}')
        conditions.extend(read(audit/'result.json')['conditions'])
        for parts in read(audit/'raw-sources.json')['cells'].values():
            hashes.update({str(Path(name)/path):value for path,value in parts.items()})
        for filename, combined in tables.items():
            combined.extend(dict(lane=name, **row) for row in read_csv(audit/filename))
        for b in protocol['blocks']:
            signals.append(diagnostic_files(root,name,protocol,b,hashes,[],[],[]))
    result = [condition(rate, conditions, registry['deadline_s']) for rate in RATES]
    candidate = all(c['passed'] == c['quarters'] == 16 for c in result)
    offers = len(tables['request-timing.csv.gz'])
    if (len(tables['cells.csv']) != 8 or len(tables['quarters.csv']) != 32
            or offers != sum(a['original_offers_checked'] for a in audits.values())
            or len({r['question'] for r in tables['targets.csv']}) != registry['distinct_questions']):
        raise ValueError('Verified data do not cover the registered design')
    for filename, rows in tables.items():
        if filename == 'targets.csv':
            write_gzip(out/'targets.csv.gz', rows)
        elif filename.endswith('.gz'):
            write_gzip(out/filename, rows)
        else:
            save_csv(out/filename, rows)
    save_csv(out/'conditions.csv', result)
    save_csv(out/'generation-progress.csv', signals)
    shutil.copyfile(root/'protocol.json', out/'protocol.json')
    write(out/'verification.json', dict(status='verified', measured_offers=offers, cells=8, intervals=32,
          target_offers=len(tables['targets.csv']), midpoint_candidate=candidate, lanes=audits))
    write(out/'raw-sources.json', hashes)
    usage = accounting({row['job'] for row in tables['cells.csv']})
    write(out/'accounting.json', usage)
    lines = ['# Midpoint experiment at 10% target work', '',
             f'Four new arrival and decoding seeds yielded **{offers:,} measured offers in eight L40S server starts**. '
             f'The two rates used the same question pool in each pair, with {registry["distinct_questions"]} distinct questions across pairs. '
             '[Registered design](design.md) · [Frozen traces and orders](protocol.json) · [Independent audit](verification.json)', '',
             '| Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Margin (s) | Timely correct targets | Timely deliveries/s |',
             '|---:|---:|---:|---:|---:|---:|']
    for c in result:
        worst = f"{c['worst_p95_s']:.2f}" if c['worst_p95_s'] is not None else '∞'
        margin = f"{c['margin_s']:+.2f}" if c['margin_s'] is not None else '−∞'
        lines.append(f"| {c['peak_rps']:.2f} | {c['passed']}/16 | {worst} | {margin} | {c['timely']}/{c['target_offers']} | {c['timely_per_s']:.3f} |")
    if candidate:
        decision = 'Both rates passed every interval. The registered rule advances 7.12 at 10% to a longer test. The four reused question pools limit the claim to the new arrival patterns.'
    elif result[0]['passed'] == 16:
        decision = 'The 7.00 baseline passed every interval. The 7.12 midpoint missed the deadline, so 7.00 remains the supported peak at 10% on these workloads.'
    else:
        decision = 'The 7.00 baseline missed the deadline on the new arrivals. The paired comparison therefore cannot advance 7.12. A lower peak needs testing at 10%.'
    lines.extend(['', decision+' [Condition totals](conditions.csv) · [Individual requests](request-timing.csv.gz) · [Target scores](targets.csv.gz)', ''])
    missed = [r for r in tables['quarters.csv'] if r['meets_loose'] != 'True']
    for row in missed:
        value = f"{float(row['unconditional_p95_s']):.2f}" if row['unconditional_p95_s'] else '∞'
        lines.append(f"- Panel {row['seed']} at {int(row['load'][1:])/100:.2f} missed {row['phase']} ({row['period']}) with a background p95 of {value} seconds.")
    stalled = sum(r['observed_recurrence'] for r in signals)
    lines.extend(['', f'The ten-second active-generation pause criterion was met in {stalled}/8 runs. '
                  f'The longest observed stretch with an unchanged counter and active requests was {max(r["longest_flat_s"] for r in signals):.2f} seconds. '
                  '[Generation counters](generation-progress.csv) · [All intervals](quarters.csv) · [Individual runs](cells.csv)', ''])
    if usage['complete']:
        lines.extend([f"Slurm recorded {usage['gpu_hours']:.2f} L40S GPU-hours. [Job accounting](accounting.json)", ''])
    lines.extend([f"The original cluster workspace retains the traces, model responses and server logs under `evaluation-results/{root.name}/`. "
                  '[Raw-file hashes](raw-sources.json) · [Workload preparation](../../../../cluster/refine_capacity_rate.py) · [Analysis code](../../../../cluster/report_rate_refinement.py)'])
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    for source in sorted(out.iterdir(), key=lambda path: path.name == 'README.md'):
        stage = dest/(source.name+'.part')
        shutil.copyfile(source,stage)
        stage.replace(dest/source.name)
    print(f'Verified eight runs and {offers} offers. Midpoint qualified: {candidate}.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    finish(read(parser.parse_args().study))
