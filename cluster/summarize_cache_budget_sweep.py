"""Publish the operating points, paired comparisons, and Slurm accounting."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

from controller_study import read, sha, write
from report_cache_budget_sweep import report


def percent(value):
    return f'{100*value:+.1f}%'


def number(value, places=1):
    return 'unavailable' if value is None else f'{value:,.{places}f}'


def plot(result, protocol, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    by_key={(c['load'],c['cache'],c['budget']):c for c in result['conditions']}
    fig,axes=plt.subplots(1,2,figsize=(10,4.25),layout='constrained')
    colors={1:'#26639e',2:'#ba4d23'}
    style={2048:('-', 'o'),1536:('--','s')}
    for factor in (1,2):
        for budget in (2048,1536):
            rows=[by_key[(load,factor,budget)] for load in protocol['loads'] if (load,factor,budget) in by_key]
            rates=[protocol['loads'][r['load']][0]/50 for r in rows]
            for ax,key in zip(axes,('goodput','max_quarter_p95_s')):
                ax.plot(rates,[r[key] for r in rows],color=colors[factor],linestyle=style[budget][0],
                        marker=style[budget][1],markersize=6,linewidth=2,markerfacecolor='white' if budget==1536 else colors[factor])
    axes[0].set_ylabel('Timely deliveries per second')
    axes[1].set_ylabel('Worst background interval p95 (s)')
    axes[1].axhline(result['deadline_s'],color='#48525c',linestyle=':',linewidth=1.4)
    for ax in axes:
        ax.set_xticks([4,6,7.98],['4.00','6.00','7.98'])
        ax.set_xlabel('Pressure-phase background offers per second')
        ax.grid(axis='y',alpha=.22);ax.spines[['right','top']].set_visible(False)
    legend=[Line2D([],[],color=colors[f],linewidth=3,label=f'{55664*f:,} KV tokens') for f in (1,2)]
    legend += [Line2D([],[],color='#253340',linestyle=style[b][0],marker=style[b][1],label=f'{b:,} output tokens') for b in (2048,1536)]
    legend += [Line2D([],[],color='#48525c',linestyle=':',label='24.75 s deadline')]
    fig.legend(handles=legend,loc='outside lower center',ncols=3,frameon=False,fontsize=9)
    for suffix in ('png','pdf'):
        fig.savefig(out/('operating-points.'+suffix),dpi=170)
    plt.close(fig)


def document(result, protocol, accounting, out):
    by_key={(c['load'],c['cache'],c['budget']):c for c in result['conditions']}
    conditions=[(1,2048),(2,2048),(1,1536),(2,1536)]
    loads=list(protocol['loads'])
    n=result['unique_questions']
    lines=['# KV cache and output budget across three traffic loads','',
           f"{result['matched_blocks']} matched panel/load blocks completed on {len(accounting['devices'])} physical L40S GPU(s). "
           f"The study measured {result['completed_cells']} cells, {result['target_offers']:,} real target offers on {n} fresh MATH questions "
           f"and {result['background_offers']:,} synthetic background offers. Each matched configuration faced identical arrivals, prompts and generation seeds. "
           'The same questions repeated across loads. [Frozen design](design.md) · [Source and cohort](provenance.json)','',
           '## Background latency and useful throughput','',
           'The background deadline is 24.75 seconds. Each load has four 50-second measurement intervals in each of four independent panels. '
           'Goodput counts timely correct answers plus timely background deliveries per wall-second over the entire cell, including warm-up and drain.','',
           '| Pressure / recovery (offers/s) | KV tokens | Output budget | Timely correct | Eventual correct | Timely background | Goodput / s | Intervals meeting p95 | Worst p95 (s) |',
           '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for load in loads:
        rates=' / '.join(f'{v/50:.2f}' for v in protocol['loads'][load])
        for factor,budget in conditions:
            c=by_key.get((load,factor,budget))
            if c:
                p95=number(c['max_quarter_p95_s'],2) if c['max_quarter_p95_s'] is not None else 'unbounded'
                lines.append(f"| {rates} | {55664*factor:,} | {budget:,} | {c['timely']}/{c['targets']} | {c['eventual']}/{c['targets']} | {c['timely_background']:,}/{c['background']:,} | {c['goodput']:.3f} | {c['pass_quarters']}/{c['quarters']} | {p95} |")
    lines+=['','![Whole-server goodput and background p95 by pressure rate, cache capacity and output budget](operating-points.png)','',
            '[Printable figure](operating-points.pdf) · [All quarter latencies and queue measurements](quarters.csv) · [Target grades](targets.csv)','',
            '## Operating points','']
    for o in result['operating_points']:
        passing=', '.join(o['feasible_loads']) if o['feasible_loads'] else 'none'
        lines.append(f"- {55664*o['cache']:,} KV tokens and {o['budget']:,} output tokens passed every background interval at the following loads — {passing}.")
    lines+=['','Each complete load has 16 checks. The maximum of their failure-aware p95 values determines the pass. These points apply to the measured model, hardware, target rate and square-wave workload.','',
            '## Matched differences','',
            'Changes in throughput use pooled timely deliveries and elapsed seconds within each condition. The range covers the four matched panels. '
            'Accuracy intervals use paired resampling of questions within those panels and are conditional on the observed workloads.','',
            '| Load | Change | Goodput difference | Range across panels | Timely accuracy difference (points, 95% CI) | Eventual accuracy difference (points, 95% CI) |',
            '|---|---|---:|---:|---:|---:|']
    for c in result['contrasts']:
        what=(f"Double cache at {c['budget']:,} tokens" if c['comparison']=='cache' else f"1,536 vs 2,048 at {55664*c['cache']:,} KV tokens")
        rg=c['panel_goodput_range']
        def pp(metric):
            x=c[metric]; lo,hi=x['ci95'];return f"{100*x['value']:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}]"
        lines.append(f"| {c['load']} | {what} | {percent(c['relative_goodput'])} | {percent(rg[0])} to {percent(rg[1])} | {pp('timely_accuracy')} | {pp('eventual_accuracy')} |")
    accepted=[c for c in result['contrasts'] if c['short_budget_qualified']]
    lines+=['','The prespecified shorter-budget rule requires all 16 background intervals to pass, higher aggregate goodput, and lower 95% bounds of at least −5 points on both timely and eventual accuracy.']
    if accepted:
        lines+=['','The combinations clearing that rule were '+', '.join(f"{c['load']} load with {55664*c['cache']:,} KV tokens" for c in accepted)+'.']
    else:
        lines+=['','Across these loads, the shorter budget cleared all three criteria in zero configurations.']
    interactions=result['cache_gain_ratio_short_over_standard_minus_one']
    if interactions:
        text=', '.join(load+' '+percent(interactions[load]) for load in loads if load in interactions)
        lines+=['','The multiplicative throughput gain from doubling cache at 1,536 tokens, divided by its gain at 2,048 tokens, differed from one as follows — '+text+'.']
    lines+=['','## GPU resources and response quality','',
            '| Load | KV tokens | Output budget | Target tokens | Preemptions | Mean GPU memory (GiB) | Peak GPU memory (GiB) | GPU joules per timely delivery |',
            '|---|---:|---:|---:|---:|---:|---:|---:|']
    for load in loads:
        for factor,budget in conditions:
            c=by_key.get((load,factor,budget))
            if c:
                mem=lambda field:number(c[field]/1024,2) if c[field] is not None else 'unavailable'
                lines.append(f"| {load} | {55664*factor:,} | {budget:,} | {c['target_tokens']:,} | {c['preemptions']:,} | {mem('mean_memory_mib')} | {mem('peak_memory_mib')} | {number(c['energy_per_timely'])} |")
    lines+=['','Memory uses whole-device samples during the 200-second measured workload. Energy integrates GPU power over each cell’s full telemetry window. '
            'Preemptions use the change in the server counter. [Per-cell measurements](cells.csv) · [Condition totals](conditions.csv) · [Full estimates and by-panel differences](result.json)','',
            f"Slurm recorded {accounting['gpu_seconds']/3600:.2f} GPU-hours. The CPU suite passed {accounting['cpu_suite']['tests']} tests. "
            '[Accounting and checks](accounting.json) · [Immutable input fingerprints](SHA256.json) · [Raw output fingerprints](measured-sources.json)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')


def accounting(study, out, result):
    root=Path(study['root'])
    gpu_jobs={p.name.removeprefix('job-') for p in root.glob('job-*') if (p/'hardware.json').is_file()}
    gpu_jobs.add(read(root/'submission.json')['job_id'])
    cpu=read(root/'cpu-submission.json')['job']
    ids=sorted(gpu_jobs|{cpu})
    table=subprocess.check_output(['sacct','-X','-P','-j',','.join(ids),'-o',
          'JobID,State%30,ExitCode,Start,End,ElapsedRaw,AllocTRES%110,NodeList'],text=True)
    rows={r['JobID']:r for r in csv.DictReader(table.splitlines(),delimiter='|') if r['JobID'] in ids}
    if set(rows)!=set(ids) or any(r['State'] in ('RUNNING','PENDING','COMPLETING','CONFIGURING') for r in rows.values()):
        raise ValueError('Slurm accounting is still active or incomplete')
    if any('gres/gpu=1' not in rows[job]['AllocTRES'] for job in gpu_jobs if int(rows[job]['ElapsedRaw'])):
        raise ValueError('GPU allocation does not match one GPU per running job')
    suite=ET.parse(root/'cpu-tests-slurm.xml').getroot().find('testsuite').attrib
    if rows[cpu]['ExitCode']!='0:0' or any(int(suite[f]) for f in ('failures','errors','skipped')):
        raise ValueError('CPU suite did not pass')
    planned=read(root/'inputs/protocol.json')['blocks']
    if result['completed_cells']==48:
        expected_bg=sum(2*sum(v) for v in read(root/'inputs/protocol.json')['loads'].values())*16
        if (len(planned)!=12 or result['quarter_checks']!=192 or result['target_offers']!=2304
                or result['unique_questions']!=192 or result['background_offers']!=expected_bg):
            raise ValueError('Final sample counts differ from the design')
    output=dict(jobs=rows,gpu_seconds=sum(int(rows[job]['ElapsedRaw']) for job in gpu_jobs),
                cpu_suite=suite,devices=sorted({read(p)['uuid'] for p in root.glob('job-*/hardware.json')}),
                inputs_validated=(root/'validation.log').read_text().strip(),raw_root=str(root))
    write(out/'accounting.json',output)
    (out/'slurm-accounting.txt').write_text(table)
    shutil.copyfile(root/'cpu-tests-slurm.xml',out/'cpu-tests.xml')
    return output


def main(study):
    root=Path(study['root']);out=Path(study['curated_output'])
    report(study,out,require_complete=True)
    result=read(out/'result.json');protocol=read(root/'inputs/protocol.json')
    info=accounting(study,out,result)
    plot(result,protocol,out)
    document(result,protocol,info,out)
    checkpoints=read(out/'measured-sources.json')
    checkpoints['publishing_sha256']=sha(Path(__file__))
    write(out/'measured-sources.json',checkpoints)
    for job,row in info['jobs'].items():
        path=Path(study['repo'])/'evaluation-results/gpu-jobs'/f'submission-{job}.json'
        if path.is_file():
            record=read(path);record.update(scheduler_state=row['State'],elapsed_s=int(row['ElapsedRaw']),
                 current_stage='Results collected',report=str(out/'README.md'),completion=str(out/'accounting.json'))
            write(path,record)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    main(read(parser.parse_args().study))
