"""Grade, audit and publish the long paired L40S burst experiment."""
import argparse
from collections import defaultdict
import math
from pathlib import Path
import shutil
from xml.etree import ElementTree

from controller_report import save_csv
from controller_study import read, sha, write
from long_burst_capacity import DURATION, INTERVAL, RATES, SEEDS
from publish_capacity_confirmation import accounting
from report_admission_pacing import report
from report_capacity_confirmation import diagnostic_files, read_csv, write_gzip
from verify_admission_pacing import verify
from verify_long_burst_inputs import check


def rolling_peak(times, width):
    """Largest arrival count in a half-open rolling window, keeping tied timestamps."""
    ordered = sorted(times)
    left, largest = 0, 0
    for right, t in enumerate(ordered):
        while t-ordered[left]>=width:
            left += 1
        largest = max(largest, right-left+1)
    return largest/width


def compare_shared(events, lane):
    selected = {rate:{r['event']:r for r in events if r['lane']==lane and r['load']==rate} for rate in RATES}
    low, high = (selected[k] for k in RATES)
    if not low.keys()<high.keys():
        raise ValueError(f'Recorded completions do not cover nested offers in {lane}')
    result = []
    for stream in ('background','target'):
        shared = [k for k,v in low.items() if v['stream']==stream]
        extra = [r for k,r in high.items() if k not in low and r['stream']==stream]
        scores = []
        for k in shared:
            a,b = low[k],high[k]
            if (a['offered_at_s'],a['stream'],a['question'])!=(b['offered_at_s'],b['stream'],b['question']):
                raise ValueError(f'Shared offer or prompt changed for {k}')
            scores.append((a['useful']=='True',b['useful']=='True'))
        result.append(dict(lane=lane,stream=stream,shared=len(shared),timely_r700=sum(a for a,b in scores),
                      timely_r712=sum(b for a,b in scores),gained=sum(b and not a for a,b in scores),
                      lost=sum(a and not b for a,b in scores),higher_only=len(extra),
                      timely_higher_only=sum(r['useful']=='True' for r in extra)))
    return result


def summarize(rate, intervals, cells, requests, grades, limit):
    group = [c for c in cells if c['load']==rate]
    qs = [q for q in intervals if q['load']==rate]
    if len(group)!=4 or len(qs)!=48 or {int(c['seed']) for c in group}!=set(SEEDS):
        raise ValueError(f'Incomplete rate comparison for {rate}')
    expected = {(str(seed),f'interval-{i}') for seed in SEEDS for i in range(1,13)}
    if {(q['seed'],q['phase']) for q in qs}!=expected or any(q['period']!='recorded' for q in qs):
        raise ValueError('Wrong number or type of measured intervals')
    latencies = defaultdict(list)
    for r in requests:
        if r['load']==rate and r['stream']=='background':
            elapsed = float(r['finished_at_s'])-float(r['offered_at_s']) if r['status']=='completed' else math.inf
            latencies[r['seed'],r['phase']].append(elapsed)
    if latencies.keys()!=expected:
        raise ValueError('Missing original-offer cohorts')
    p95s = []
    for q in qs:
        values = latencies[q['seed'],q['phase']]
        p95 = sorted(values)[math.ceil(.95*len(values))-1]
        recorded = float(q['unconditional_p95_s']) if q['unconditional_p95_s'] else math.inf
        if not math.isclose(p95,recorded,abs_tol=1e-8) or (p95<=limit)!=(q['meets_loose']=='True'):
            raise ValueError('Raw offer-clock percentile or deadline decision changed')
        p95s.append(p95)
    counts = {name:sum(int(c[name]) for c in group) for name in ('background_offers','timely_background',
              'target_offers','timely','correct','transport_failures','dropped','target_tokens','bg_tokens')}
    if (sum(len(v) for v in latencies.values())!=counts['background_offers']
            or sum(x<=limit for v in latencies.values() for x in v)!=counts['timely_background']
            or sum(r['timely']=='True' for r in grades if r['load']==rate)!=counts['timely']):
        raise ValueError('Request-level grades or background totals disagree')
    wall = sum(float(c['wall_s']) for c in group)
    worst = max(p95s)
    return dict(load=rate,share=10,reference_peak_rps=int(rate[1:])/100,passed=sum(x<=limit for x in p95s),
                intervals=len(p95s),worst_p95_s=worst if math.isfinite(worst) else None,
                margin_s=limit-worst if math.isfinite(worst) else None,**counts,wall_s=wall,
                timely_per_s=(counts['timely_background']+counts['timely'])/wall,
                actual_target_token_share=counts['target_tokens']/(counts['target_tokens']+counts['bg_tokens']))


def plot(intervals, limit, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2,2,figsize=(10.4,6.4),sharex=True,sharey=True,layout='constrained')
    finite = [float(r['unconditional_p95_s']) for r in intervals if r['unconditional_p95_s']]
    ceiling = max([limit,*finite])*1.08
    for i,ax in enumerate(axes.flat,1):
        for rate,color,marker in [('r700','#225b81','o'),('r712','#ac5b26','s')]:
            rows = sorted((q for q in intervals if q['lane']==f'pair-{i}' and q['load']==rate),
                          key=lambda q:int(q['phase'].split('-')[-1]))
            xs = list(range(50,DURATION+1,50))
            ys = [float(q['unconditional_p95_s']) if q['unconditional_p95_s'] else float('nan') for q in rows]
            ax.plot(xs,ys,color=color,marker=marker,markersize=4,linewidth=1.5,label=f'{int(rate[1:])/100:.2f} requests/s')
            for x,y in zip(xs,ys):
                if not math.isfinite(y):
                    ax.annotate('∞',(x,ceiling),color=color,ha='center',va='top')
        ax.axhline(limit,color='#515357',linestyle='--',linewidth=1.1,label='24.75 s deadline')
        ax.set_title(f'Excerpt {i}',loc='left')
        ax.set_xticks([50,150,300,450,600])
        ax.set_ylim(top=ceiling)
        ax.grid(axis='y',alpha=.24)
        ax.spines[['top','right']].set_visible(False)
    fig.supxlabel('End of 50-second interval (s after warmup)')
    fig.supylabel('Background p95 from original offer (s)')
    axes.flat[0].legend(fontsize=8,frameon=False,loc='best')
    fig.savefig(path,dpi=160)
    plt.close(fig)


def describe(out, protocol, result, signals, shared, usage, cpu):
    lo,hi = result
    if lo['passed']==hi['passed']==48:
        decision = 'Both rates met the background deadline in every interval. The registered comparison supports 7.12 requests/s at 10% target work on these four excerpts.'
    elif lo['passed']==48:
        decision = 'The 7.00 reference met every deadline. At 7.12, the background p95 exceeded the limit in at least one interval. Keep 7.00 as the tested operating point on these excerpts.'
    else:
        decision = 'The 7.00 reference missed at least one deadline. The paired test therefore provides no common operating point at these rates across all four excerpts.'
    lines = ['# L40S capacity on longer bursty arrival traces','',decision,'',
             'Four disjoint BurstGPT excerpts were each replayed for ten minutes at 10% planned target work, with two fresh servers on one L40S per pair. '
             'The 7.00 and 7.12 figures are the busiest fixed 50-second reference background rates before MATH substitution. The reference means were 4.71 and 4.79 requests/s. '
             'The deadline was 24.745878 seconds. [Registered design](design.md) · [Source windows and orders](protocol.json) · [Verified offers](input-check.json)','',
             '| Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Margin (s) | Timely background | Timely correct targets | Timely deliveries/s | Actual target token share |',
             '|---:|---:|---:|---:|---:|---:|---:|---:|']
    for c in result:
        value = f"{c['worst_p95_s']:.2f}" if c['worst_p95_s'] is not None else '∞'
        margin = f"{c['margin_s']:+.2f}" if c['margin_s'] is not None else '−∞'
        lines.append(f"| {c['reference_peak_rps']:.2f} | {c['passed']}/48 | {value} | {margin} | {c['timely_background']:,}/{c['background_offers']:,} | {c['timely']:,}/{c['target_offers']:,} | {c['timely_per_s']:.3f} | {100*c['actual_target_token_share']:.2f}% |")
    percent = 100*(hi['timely_per_s']/lo['timely_per_s']-1)
    target = [r for r in shared if r['stream']=='target']
    lines += ['', f"Timely deliveries per second changed by {percent:+.2f}% at the higher rate. "
              f"Among {sum(r['shared'] for r in target):,} identical target offers, the higher rate gained {sum(r['gained'] for r in target)} timely correct answers and lost {sum(r['lost'] for r in target)}. "
              f"It also delivered {sum(r['timely_higher_only'] for r in target)} timely correct answers from {sum(r['higher_only'] for r in target)} additional target offers. "
              '[Totals](conditions.csv) · [Paired changes by stream](shared-outcomes.csv) · [Per-question grades](targets.csv.gz)', '',
              '![Background p95 across twelve consecutive intervals in each of four arrival excerpts](latency.png)', '',
              'Only invocation timing comes from BurstGPT. Each excerpt was time-scaled and thinned to preserve the previous reference peak and mean. '
              'Shared requests retained their timestamps, prompts and decoding seeds. The MATH panels were disjoint within this experiment and reused earlier question banks. '
              '[Wang et al., BurstGPT, KDD 2025](https://doi.org/10.1145/3711896.3737413) · [Source data, CC BY 4.0](https://github.com/HPMLL/BurstGPT/tree/d895a53bb7b8ec137d0d2fe203b335835a78c10a) · [Individual source timestamps](source-arrivals.csv.gz) · [Measured rolling peaks](arrival-shapes.csv)', '']
    outages = sum(s['observed_recurrence'] for s in signals)
    gaps = sum(s['gaps_over_2_5s'] for s in signals)
    lines += [f'The generation counter met the ten-second active-pause criterion in {outages}/8 measurement windows. '
              f"The longest observed stretch was {max(s['longest_flat_s'] for s in signals):.2f} seconds. The monitor recorded {gaps} gaps longer than 2.5 seconds. "
              '[Generation counters](generation-progress.csv) · [Per-interval queue and latency measurements](intervals.csv)','',
              '## Reproduction','',
              f"The independent audit regraded the generated answers and checked {sum(c['target_offers']+c['background_offers'] for c in result):,} original offers and 96 interval percentiles. "
              '[Individual request timings](request-timing.csv.gz) · [Per-run totals](cells.csv) · [Audit and raw-file hashes](verification.json)']
    if usage['complete']:
        lines += ['',f"Slurm recorded {usage['gpu_hours']:.2f} L40S GPU-hours. [Job accounting](accounting.json)"]
    if cpu is not None:
        lines += ['',f"All {cpu} CPU tests passed. [Test receipt](cpu-tests.xml)"]
    lines += ['', 'The archived study JSON can be passed to `cluster/report_long_burst_capacity.py` to repeat the full audit. '
              '[Workload preparation](../../../cluster/long_burst_capacity.py) · [Workload verification](../../../cluster/verify_long_burst_inputs.py) · [Analysis](../../../cluster/report_long_burst_capacity.py) · [Previous midpoint study](../2026-12-05-capacity-confirmation/rate-refinement/README.md)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')


def finish(study):
    root, dest = Path(study['root']),Path(study['curated_output'])
    protocol = read(root/'protocol.json')
    checks = check(study)
    if checks!=read(root/'input-check.json'):
        raise ValueError('Frozen workload check has changed')
    out = root/'verified-results'
    out.mkdir(exist_ok=True)
    tables = {f:[] for f in ('cells.csv','quarters.csv','targets.csv','request-timing.csv.gz')}
    receipts, raw_hashes, signals, shapes = {}, {}, [], []
    clock_rows = read_csv(root/'source-arrivals.csv.gz')
    for entry in protocol['pairs']:
        lane = entry['lane']
        local = root/lane
        p = read(local/'inputs/protocol.json')
        spec, audit = read(local/'study.json'),local/'audit'
        report(spec,audit)
        verify(spec,audit)
        receipts[lane] = read(audit/'verification.json')
        cells = read_csv(audit/'cells.csv')
        if len(cells)!=2 or len({(c['job'],c['uuid']) for c in cells})!=1:
            raise ValueError(f'Physical L40S or job assignment differed in {lane}')
        for part in read(audit/'raw-sources.json')['cells'].values():
            raw_hashes.update({str(Path(lane)/k):v for k,v in part.items()})
        for name, combined in tables.items():
            combined.extend(dict(lane=lane,**row) for row in read_csv(audit/name))
        for block in p['blocks']:
            signals.append(diagnostic_files(root,lane,p,block,raw_hashes,[],[],[]))
            rate = block['load']
            rows = [r for r in clock_rows if r['lane']==lane]
            streams = {'reference':[r for r in rows if r['reference_'+rate]=='True'],
                       'all measured':[r for r in rows if r['stream_'+rate]],
                       'background':[r for r in rows if r['stream_'+rate]=='background']}
            for kind, part in streams.items():
                times = [float(r['offer_s']) for r in part]
                peak = max(sum(r['phase']==f'interval-{i}' for r in part) for i in range(1,13))/INTERVAL
                shapes.append(dict(lane=lane,load=rate,stream=kind,offers=len(part),mean_rps=len(part)/DURATION,
                              fixed_50s_peak_rps=peak,rolling_50s_peak_rps=rolling_peak(times,50),rolling_10s_peak_rps=rolling_peak(times,10)))
    cells, qs, grades, offers = (tables[n] for n in ('cells.csv','quarters.csv','targets.csv','request-timing.csv.gz'))
    if len(offers)!=checks['measured_offers'] or len(signals)!=8 or len(qs)!=96 or len(cells)!=8:
        raise ValueError('Missing registered runs or intervals')
    shared = [row for lane in receipts for row in compare_shared(offers,lane)]
    result = [summarize(rate,qs,cells,offers,grades,protocol['deadline_s']) for rate in RATES]
    for name, rows in [('cells',cells),('intervals',qs),('conditions',result),('arrival-shapes',shapes),
                       ('shared-outcomes',shared),('generation-progress',signals)]:
        save_csv(out/(name+'.csv'),rows)
    write_gzip(out/'request-timing.csv.gz',offers)
    write_gzip(out/'targets.csv.gz',grades)
    usage = accounting({c['job'] for c in cells})
    write(out/'accounting.json',usage)
    write(out/'verification.json',dict(status='verified',archive=root.name,runs=len(cells),intervals=len(qs),
        measured_offers=len(offers),target_offers=len(grades),midpoint_passed_with_baseline=all(c['passed']==48 for c in result),
        input_verification=checks,lanes=receipts,raw_files_sha256=raw_hashes))
    for name in ('input-check.json','protocol.json','source-arrivals.csv.gz'):
        shutil.copyfile(root/name,out/name)
    plot(qs,protocol['deadline_s'],out/'latency.png')
    cpu = None
    if (root/'cpu-tests.xml').exists():
        suite = ElementTree.parse(root/'cpu-tests.xml').find('testsuite')
        if suite is None or any(int(suite.get(k)) for k in ('skipped','errors','failures')):
            raise ValueError('Incomplete CPU test receipt')
        cpu = suite.get('tests')
        shutil.copyfile(root/'cpu-tests.xml',out/'cpu-tests.xml')
    describe(out,protocol,result,signals,shared,usage,cpu)
    for source in sorted(out.iterdir(),key=lambda path:path.name=='README.md'):
        temp = dest/(source.name+'.part')
        shutil.copyfile(source,temp)
        temp.replace(dest/source.name)
    print(f'Verified {len(cells)} L40S runs, {len(offers)} offers and {len(qs)} 50-second intervals.',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    finish(read(parser.parse_args().study))
