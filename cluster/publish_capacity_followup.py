"""Publish the three matched experiments, request timing, comparisons and accounting."""
import argparse
import csv
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from controller_study import read, sha, write
from report_capacity_followup import report


def num(v, digits=2):
    return 'unavailable' if v is None else f'{v:,.{digits}f}'


def interval(effect):
    low,high=effect['ci95']
    return f"{100*effect['value']:+.1f} [{100*low:+.1f}, {100*high:+.1f}]"


def figures(result, protocol, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    data=result['conditions']; cache_colors={1:'#2b6198',2:'#bc542c'}
    fig,axes=plt.subplots(1,3,figsize=(13.5,4.4),layout='constrained')
    for cache in (1,2):
        original=sorted((c for c in data if c['stage']=='boundary' and c['cache']==cache),key=lambda c:c['rate'])
        rates=[protocol['loads'][c['rate']][0]/50 for c in original]
        axes[0].plot(rates,[c['max_quarter_p95_s'] for c in original],color=cache_colors[cache],marker='o',
                     label=f'{55664*cache:,} KV tokens',linewidth=2)
        bursts={c['shape']:c for c in data if c['stage']=='bursts' and c['cache']==cache}
        if bursts:
            axes[1].plot([0,1],[bursts[k]['max_quarter_p95_s'] for k in ('short','long')],
                         color=cache_colors[cache],marker='o',linewidth=2)
    axes[0].set(title='Capacity boundary',xlabel='Peak background offers / s',ylabel='Worst background interval p95 (s)')
    axes[0].set_xticks([6.5,7.,7.5])
    axes[1].set(title='Held-out Azure arrivals',xlabel='Recorded burst duration group')
    axes[1].set_xticks([0,1],['Shorter','Longer'])
    axes[1].set_xlim(-.25,1.25)
    for ax in axes[:2]:ax.axhline(result['deadline_s'],color='#555',linestyle=':',label='24.75 s deadline')
    axes[0].legend(frameon=False,fontsize=8,loc='best')
    for name,marker,color,label in [('2048','o','#28496d','Fixed 2,048'),('blind-midpoint','s','#a36a19','Random shortening'),
                                   ('queue-midpoint','^','#2b8564','Queue-aware')]:
        subset=sorted((c for c in data if c['stage']=='routing' and c['policy']==name),key=lambda c:c['share'])
        axes[2].plot([c['share'] for c in subset],[c['goodput'] for c in subset],marker=marker,color=color,label=label,linewidth=2)
    axes[2].set(title='Routed workload share',xlabel='Planned target output share',ylabel='Timely deliveries per second')
    axes[2].set_xticks([10,20],['10%','20%']);axes[2].legend(frameon=False,fontsize=8,loc='best')
    for ax in axes:
        ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.22)
    fig.savefig(out/'serving-results.png',dpi=170);fig.savefig(out/'serving-results.pdf');plt.close(fig)


def accounting(study,out):
    root=Path(study['root']);jobs=read(out/'jobs.json')
    gpu={jobs[stage] for stage in ['boundary','bursts','routing']}
    for stage in [root,root/'bursts',root/'routing']:
        gpu.update(p.name.removeprefix('job-') for p in stage.glob('job-*') if (p/'hardware.json').exists())
    job_ids=sorted(gpu|{jobs['cpu']})
    table=subprocess.check_output(['sacct','-X','-P','-j',','.join(job_ids),'-o',
                'JobID,State%35,ExitCode,Start,End,ElapsedRaw,AllocTRES%110,NodeList'],text=True)
    rows={v['JobID']:v for v in csv.DictReader(table.splitlines(),delimiter='|') if v['JobID'] in job_ids}
    if set(rows)!=set(job_ids) or any(v['State'].split()[0] in ('PENDING','RUNNING','COMPLETING','CONFIGURING') for v in rows.values()):
        raise ValueError('Experiment accounting still active')
    gpus=[rows[job] for job in gpu if int(rows[job]['ElapsedRaw'])]
    if any('gres/gpu=1' not in v['AllocTRES'] for v in gpus):raise ValueError('Expected one GPU per allocation')
    ordered=sorted(gpus,key=lambda v:v['Start'])
    if any(a['End']>b['Start'] for a,b in zip(ordered,ordered[1:])):raise ValueError('GPU allocations overlapped')
    suite=ET.parse(root/'cpu-tests-slurm.xml').getroot().find('testsuite').attrib
    if rows[jobs['cpu']]['ExitCode']!='0:0' or any(int(suite[k]) for k in ('errors','failures','skipped')):
        raise ValueError('CPU suite did not pass')
    devices={stage:[read(v) for v in folder.glob('job-*/hardware.json')] for stage,folder in [
            ('boundary',root),('bursts',root/'bursts'),('routing',root/'routing')]}
    totals=dict(gpu_seconds=sum(int(v['ElapsedRaw']) for v in gpus),jobs=rows,hardware=devices,cpu_suite=suite,
                source_inputs=sha(root/'inputs/SHA256.json'),source_options=sha(root/'extension/SHA256.json'),
                boundary_fixture=(root/'boundary-fixture.log').read_text().strip(),
                followup_fixture=(root/'extension-fixture.log').read_text().strip())
    write(out/'accounting.json',totals);(out/'slurm-accounting.txt').write_text(table)
    return totals


def document(study,r,account,out):
    root=Path(study['root']);protocol=read(root/'inputs/protocol.json');active=r['selection']['rate'];catalog=read(root/'extension/catalog.json')[active]
    conditions=r['conditions'];limit=r['deadline_s']
    boundary=sorted((c for c in conditions if c['stage']=='boundary'),key=lambda c:(c['rate'],c['cache']))
    bursts=sorted((c for c in conditions if c['stage']=='bursts'),key=lambda c:(c['cache'],c['shape']=='long'))
    routes=sorted((c for c in conditions if c['stage']=='routing'),key=lambda c:(c['share'],['2048','blind-midpoint','queue-midpoint'].index(c['policy'])))
    high,low=protocol['all_rates'][active];n=((high+low)*2)
    lines=['# Serving capacity, recorded bursts and controllable work','',
          f"Three experiments used {r['cells']} matched cells, {r['target_offers']:,} target offers on {r['unique_questions']:,} distinct MATH questions and {r['background_offers']:,} synthetic background offers. "
          f"The latency deadline was {limit:.2f} seconds. A setting clears a workload when its background p95 meets that deadline in all 16 intervals across four panels. "
          '[Frozen design](design.md) · [Boundary assignments](protocol.json) · [Follow-up data and orders](followup-protocol.json)','',
          '## Capacity boundary','',
          '| Peak / recovery background offers/s | KV tokens | Intervals passing | Worst p95 (s) | Timely correct | Eventual correct | Timely background | Goodput / s | Preemptions |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for c in boundary:
        rates=' / '.join(f'{v/50:.2f}' for v in protocol['loads'][c['rate']])
        lines.append(f"| {rates} | {55664*c['cache']:,} | {c['pass_quarters']}/{c['quarters']} | {num(c['max_quarter_p95_s'])} | {c['timely']}/{c['targets']} | {c['eventual']}/{c['targets']} | {c['timely_background']:,}/{c['background']:,} | {c['goodput']:.3f} | {c['preemptions']:,} |")
    for f in [1,2]:
        passed=[protocol['loads'][c['rate']][0]/50 for c in boundary if c['cache']==f and c['feasible']]
        highest=max([6.,*passed])
        lines+=['',f'The highest measured passing peak with {f*55664:,} KV tokens was {highest:.2f} background requests/s, including the earlier 6.00 anchor.']
    lines+=['',f'The selection rule chose the {high/50:.2f} peak and {low/50:.2f} recovery workload. The later Azure replays matched its mean demand. The earlier 7.98 anchor was measured in the preceding experiment. [Prior operating points](../2026-12-03-cache-budget-load/README.md) · [Every interval](quarters.csv)','',
           '## Held-out Azure bursts','',
           f"Each shape offered the same {n} background requests and 48 real targets over 200 seconds per panel, or {n/200:.2f} background requests/s on average. "
           'The original timestamps were rescaled to this duration. The maximum consecutive time in busy 2-second bins distinguishes the eight disjoint excerpts. The pinned data are from the Azure Public Dataset, licensed CC BY 4.0 and attributed to Patel et al., Splitwise, ISCA 2024. [Azure source](https://github.com/Azure/AzurePublicDataset/tree/790921015d50dd6aae7f7e47f39ba0e235ad6b08) · [Excerpt row numbers](followup-protocol.json)','',
           '| Panel seed | Shorter burst (s) | Longer burst (s) | Short / long peak arrivals per 10 s, both streams |',
           '|---:|---:|---:|---:|']
    for seed,(a,b) in zip(protocol['burst_seeds'],catalog['azure_windows']):
        lines.append(f"| {seed} | {a['longest_burst_s']} | {b['longest_burst_s']} | {a['peak_10s_offers']} / {b['peak_10s_offers']} |")
    lines+=['','| KV tokens | Burst | Intervals passing | Worst p95 (s) | Timely background | Timely correct | Goodput / s | Preemptions |',
           '|---:|---|---:|---:|---:|---:|---:|---:|']
    for c in bursts:
        lines.append(f"| {55664*c['cache']:,} | {c['shape']} | {c['pass_quarters']}/{c['quarters']} | {num(c['max_quarter_p95_s'])} | {c['timely_background']:,}/{c['background']:,} | {c['timely']}/{c['targets']} | {c['goodput']:.3f} | {c['preemptions']:,} |")
    lines+=['','Per-request timings below describe completed late background requests. Queue time ends when vLLM schedules the request. Generation time runs from the first to the last output token. The client deadline also includes dispatch, prefill and transport. Each component median uses available nonnegative measurements. The source timestamps can reset after preemption.','',
            '| KV tokens | Burst | Late backgrounds | Complete timing records | Median queue (s) | Median scheduled-to-first (s) | Median generation (s) | Median client latency (s) |',
            '|---:|---|---:|---:|---:|---:|---:|---:|']
    for c in bursts:
        t=next((v for v in r['request_timings'] if v['stage']=='bursts' and v['shape']==c['shape'] and v['cache']==c['cache'] and v['stream']=='background' and v['delivery']=='late'),None)
        if t:
            lines.append(f"| {55664*c['cache']:,} | {c['shape']} | {t['n']} | {t['complete_timing']} | {num(t['median_queue_s'])} | {num(t['median_scheduled_to_first_s'])} | {num(t['median_generation_s'])} | {num(t['median_latency_s'])} |")
        else:lines.append(f"| {55664*c['cache']:,} | {c['shape']} | 0 | 0 | — | — | — | — |")
    if r['paired_burst_timing']:
        lines+=['','For payloads late in one shape and timely in the other, the JSON also gives paired changes in queue time, generation time and latency. Each comparison uses the same prompt, requested token count and generation seed.']
    lines+=['','Timing coverage and conditional medians include the square-wave boundary, both Azure shapes and routing. [Timely and late request groups](timing-summary.csv) · [Individual measurements](request-timing.csv.gz)','',
           '## Controller at higher target shares','',
           'The fixed policy uses a 2,048-token cap. The queue-aware policy and the seeded random policy shorten exactly one third of targets to 1,536 in each matched cell. '
           'Comparisons use the same arrivals and target-generation seeds within each share. Planned demand uses the historical fixed-policy target length. Measured shares and total demand below use the new fixed-policy completions.','',
           '| Planned share | Actual fixed-policy share | Policy | Shortened | Timely correct | Eventual correct | Timely background | Intervals passing | Worst p95 (s) | Goodput / s |',
           '|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|']
    info=r['routing']
    for c in routes:
        fr=info['realized_fixed_shares'][str(c['share'])]
        lines.append(f"| {c['share']}% | {100*fr:.1f}% | {c['policy']} | {c['capped']}/{c['targets']} | {c['timely']}/{c['targets']} | {c['eventual']}/{c['targets']} | {c['timely_background']:,}/{c['background']:,} | {c['pass_quarters']}/{c['quarters']} | {num(c['max_quarter_p95_s'])} | {c['goodput']:.3f} |")
    lines+=['',f"The fixed policy's actual total output changed by {100*info['relative_fixed_demand_change']:+.2f}% between 10% and 20%. The registered demand and share check {'passed' if info['pooled_demand_matched'] else 'failed'}.",'',
           '| Share | Queue-aware comparator | Goodput difference | Range across panels | Timely accuracy gap (points, 95% CI) | Eventual accuracy gap (points, 95% CI) |',
           '|---:|---|---:|---:|---:|---:|']
    for e in sorted((x for x in r['contrasts'] if x['comparison'] in ('queue_vs_fixed','queue_vs_random')),key=lambda x:(x['share'],x['comparison'])):
        lo,hi=e['range'];name='fixed 2,048' if e['comparison']=='queue_vs_fixed' else 'equal-share random'
        lines.append(f"| {e['share']}% | {name} | {100*e['relative_goodput']:+.1f}% | {100*lo:+.1f}% to {100*hi:+.1f}% | {interval(e['timely_accuracy'])} | {interval(e['eventual_accuracy'])} |")
    for share,checks in info['registered_checks'].items():
        failed=', '.join(k.replace('_',' ') for k,v in checks.items() if not v)
        lines+=['',f"At the {share}% planned share, "+('all registered advancement checks passed.' if not failed else 'the following advancement checks failed — '+failed+'.')]
    lines+=['','Accuracy intervals use 10,000 paired resamples of target questions within panel and condition. Goodput counts timely correct targets plus timely background requests per wall-second, including warm-up and drain. Rates and timing apply to four panels per comparison on the measured L40S hardware.','',
           '![Capacity, recorded burst tail latency and routing goodput](serving-results.png)','',
           '[Printable figure](serving-results.pdf) · [Per-condition totals](conditions.csv) · [All matched effects and timing summaries](result.json) · [Target grades and actions](targets.csv) · [Raw checksums](raw-sources.json)','',
           f"Slurm recorded {account['gpu_seconds']/3600:.2f} GPU-hours across the three ordered experiments. The CPU suite passed {account['cpu_suite']['tests']} tests. "
           '[Job accounting and hardware](accounting.json) · [Per-cell telemetry and energy](cells.csv)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')


def main(study):
    out=Path(study['curated_output'])
    r=report(study,['boundary','bursts','routing'],out,complete=True)
    p=read(Path(study['root'])/'inputs/protocol.json')
    account=accounting(study,out);figures(r,p,out);document(study,r,account,out)
    for stage in ('boundary','bursts','routing'):
        job=read(out/'jobs.json')[stage];rec=Path(study['repo'])/'evaluation-results/gpu-jobs'/f'submission-{job}.json'
        if rec.exists():
            value=read(rec);row=account['jobs'][job];value.update(scheduler_state=row['State'],elapsed_s=int(row['ElapsedRaw']),
                      current_stage='Results collected',report=str(out/'README.md'),completion=str(out/'accounting.json'));write(rec,value)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('study',type=Path)
    main(read(parser.parse_args().study))
