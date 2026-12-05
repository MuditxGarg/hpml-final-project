"""Report the immediate-admission capacity boundary and audit its 7.50 repeat."""
import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

from controller_report import save_csv
from controller_study import read, sha, write
from immediate_capacity import PEAK, RATES
from report_admission_pacing import report as report_serving
from report_cap_ablation import json_rows
from verify_admission_pacing import verify


def table(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def capacity_decision(passes, previous_reference, intervals=16):
    """Conservative grid boundary, with the repeated 7.50 point required to pass twice."""
    if set(passes)!=set(RATES) or any(not 0<=n<=intervals for n in (*passes.values(),previous_reference)):
        raise ValueError('Incomplete or out-of-range interval counts')
    supported = {r:passes[r]==intervals for r in RATES}
    supported['r750'] &= previous_reference==intervals
    prefix = []
    for rate in RATES:
        if not supported[rate]:
            break
        prefix.append(rate)
    return dict(interval_passes=passes, previous_reference_passes=previous_reference,
                fully_passing_this_run=[r for r in RATES if passes[r]==intervals],
                highest_supported=prefix[-1] if prefix else None,
                first_unsupported=next((r for r in RATES if not supported[r]),None),
                nonmonotonic=any(supported[r] for r in RATES[len(prefix):]),
                reference_repeatedly_passing=supported['r750'])


def anchor_rows(study, output):
    root,previous=Path(study['root']),Path(study['previous'])
    prior_output=Path(read(previous/'study.json')['curated_output'])
    prov=read(root/'inputs/provenance.json')
    for file,key in [('result.json','previous_result_sha256'),('quarters.csv','previous_quarters_sha256'),
                     ('raw-sources.json','previous_raw_sources_sha256'),('verification.json','previous_verification_sha256')]:
        if sha(prior_output/file)!=prov[key]:
            raise ValueError(f'Historical reference file differs: {file}')
    old_sources=read(prior_output/'raw-sources.json')['cells']
    def index(path):
        return {(int(q['seed']),int(q['share']),q['phase']):q for q in table(path)
                if q['load']=='r750' and q['arm']=='immediate'}
    archived, current=index(prior_output/'quarters.csv'),index(output/'quarters.csv')
    if archived.keys()!=current.keys() or len(current)!=32:
        raise ValueError('The 7.50 repeat requires the same 32 intervals')
    limit=read(root/'inputs/protocol.json')['deadline_s']
    result=[]
    for tag,trace_hash in prov['repeated_trace_sha256'].items():
        trace_file=root/'inputs/traces'/(tag+'.json')
        if sha(trace_file)!=trace_hash or sha(previous/'inputs/traces'/trace_file.name)!=trace_hash:
            raise ValueError('Historical anchor offers changed')
        trace=read(trace_file)
        sources=old_sources[tag+'/immediate']
        raw_file,=[previous/f for f in sources if f.endswith('/jobs.jsonl')]
        if sha(raw_file)!=sources[str(raw_file.relative_to(previous))]:
            raise ValueError('Historical request logs differ')
        cohorts=defaultdict(list)
        for e,row in zip(trace['events'],json_rows(raw_file),strict=True):
            if any(row.get(k)!=v for k,v in e.items()) or row['planned_admission_s']!=e['at_s']:
                raise ValueError('Historical payload, original time or immediate release differs')
            if e['measured'] and e['stream']=='background':
                latency=row['finished_at_s']-e['at_s'] if row['status']=='completed' else math.inf
                cohorts[e['phase']].append(latency)
        share=round(100*trace['predicted_target_share'])
        for phase,latencies in sorted(cohorts.items()):
            key=trace['seed'],share,phase
            before,now=archived[key],current[key]
            latency=sorted(latencies)[math.ceil(.95*len(latencies))-1]
            expected=float(before['unconditional_p95_s']) if before['unconditional_p95_s'] else math.inf
            if not math.isclose(latency,expected,abs_tol=1e-7) or len(latencies)!=int(now['jobs']) or len(latencies)!=int(before['jobs']):
                raise ValueError('Historical interval latency or matched denominator differs')
            old_pass=latency<=limit
            if old_pass!=(before['meets_loose']=='True'):
                raise ValueError('Historical pass decision differs')
            new_latency=float(now['unconditional_p95_s']) if now['unconditional_p95_s'] else math.inf
            result.append(dict(seed=trace['seed'],share=share,phase=phase,period=now['period'],background_offers=len(latencies),
                previous_p95_s=latency if math.isfinite(latency) else None,repeat_p95_s=new_latency if math.isfinite(new_latency) else None,
                change_s=new_latency-latency if math.isfinite(latency) and math.isfinite(new_latency) else None,
                previous_pass=old_pass,repeat_pass=new_latency<=limit))
    return result


def check_design(study,output,result):
    root=Path(study['root'])
    protocol=read(root/'inputs/protocol.json')
    prov=read(root/'inputs/provenance.json')
    cells=table(output/'cells.csv')
    panel_devices=defaultdict(set)
    expected={(s,r,h) for s in protocol['seeds'] for r in RATES for h in (10,20)}
    observed=set()
    for c in cells:
        seed,rate,share=int(c['seed']),c['load'],int(c['share'])
        key=(seed,rate,share)
        offered=prov['trace_stats'][f'{seed}-{rate}-s{share}']
        if (key in observed or c['arm']!='immediate' or int(c['target_offers'])!=offered['targets']
                or int(c['background_offers'])!=offered['background']):
            raise ValueError('Wrong arm, duplicate cell or missing registered offers')
        observed.add(key)
        panel_devices[seed].add((c['job'],c['uuid']))
    if observed!=expected or len(observed)!=24 or any(len(v)!=1 for v in panel_devices.values()):
        raise ValueError('Every panel must have all six conditions on one physical GPU in one allocation')
    if result['cells']!=24 or result['quarters']!=96 or len(result['conditions'])!=6:
        raise ValueError('Incomplete capacity study')
    return {str(s):dict(zip(('job','gpu_uuid'),next(iter(v)))) for s,v in panel_devices.items()}


def plot(quarters,limit,destination):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    fig,axes=plt.subplots(1,2,figsize=(8.1,3.8),sharey=True)
    seeds=sorted({int(r['seed']) for r in quarters})
    finite=[float(r['unconditional_p95_s']) for r in quarters if r['unconditional_p95_s']]
    ceiling=max([limit]+finite)+1.5
    styles={'pressure':('#a34c22','o'),'recovery':('#14677c','s')}
    for ax,share in zip(axes,(10,20)):
        for q in quarters:
            if int(q['share'])!=share:
                continue
            phase=int(q['phase'].split('-')[-1])-1
            offset=(-.12 if q['period']=='pressure' else .12)+.033*(seeds.index(int(q['seed']))-1.5)+.012*(phase//2)
            color,marker=styles[q['period']]
            bounded=bool(q['unconditional_p95_s'])
            ax.scatter(RATES.index(q['load'])+offset,float(q['unconditional_p95_s']) if bounded else ceiling,
                       s=28,color=color,marker=marker if bounded else '^',alpha=.8,linewidth=0,zorder=3)
        ax.axhline(limit,color='#242424',ls='--',lw=1.2)
        ax.set_title(f'{share}% planned target work')
        ax.set_xlabel('Reference peak (requests/s)')
        ax.set_xticks(range(3),[f'{PEAK[r]:.2f}' for r in RATES])
        ax.set_xlim(-.48,2.48)
        ax.grid(axis='y',color='#dfdfdf',lw=.8)
        ax.spines[['right','top']].set_visible(False)
    axes[0].set_ylabel('Background interval p95 (seconds)')
    handles=[Line2D([],[],marker=m,color=c,ls='',label=k.capitalize()) for k,(c,m) in styles.items()]
    handles.append(Line2D([],[],ls='--',color='#242424',label=f'Deadline {limit:.2f} s'))
    if len(finite)!=len(quarters):
        handles.append(Line2D([],[],marker='^',ls='',color='black',label='Unbounded p95'))
    fig.legend(handles=handles,loc='upper center',ncol=len(handles),frameon=False)
    fig.tight_layout(rect=(0,0,1,.88))
    fig.savefig(destination,dpi=180,bbox_inches='tight')
    plt.close(fig)


def render(study,result):
    root,output=Path(study['root']),Path(study['curated_output'])
    limit=read(root/'inputs/protocol.json')['deadline_s']
    conditions={(c['load'],c['share']):c for c in result['conditions']}
    decisions=result['boundary_by_share']
    def fmt_rate(rate):
        return f'{PEAK[rate]:.2f} requests/s' if rate else 'no tested peak'
    common=result['highest_common_supported']
    lead=(f'**{fmt_rate(common)} was the highest tested reference peak supported at both target shares.**' if common
          else '**The tested grid did not establish a common passing peak across both target shares.**')
    lines=['# Immediate-admission capacity at 10% and 20% target work','',lead,'',
        f"Four panels covered 24 fresh server runs, including eight exact-offer repeats at 7.50. The audit checked {result['measured_requests']:,} original offers, including {result['targets']:,} targets on {result['distinct_questions']:,} distinct MATH questions. A setting clears the deadline when the failure-aware background p95 is at most {limit:.2f} seconds in all 16 intervals. [Registered design](design.md) · [Frozen workloads and orders](protocol.json)",'',
        '| Reference peak | Planned target work | Background checks passed | Worst p95 (s) | Margin (s) | Timely correct | Eventual correct | Timely background | Timely deliveries/s |',
        '|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in RATES:
        for share in (10,20):
            c=conditions[r,share]
            worst=c['max_p95_s']
            latency=f'{worst:.2f}' if worst is not None else '∞'
            margin=f'{limit-worst:+.2f}' if worst is not None else '−∞'
            lines.append(f"| {PEAK[r]:.2f} | {share}% | {c['passed']}/16 | {latency} | {margin} | {c['timely']:,}/{c['target_offers']:,} | {c['correct']:,}/{c['target_offers']:,} | {c['timely_background']:,}/{c['background_offers']:,} | {c['goodput']:.3f} |")
    lines.extend(['','![Background p95 for each pressure and recovery interval across the four panels](capacity.png)','',
        'Each throughput value divides timely correct targets plus timely background deliveries by observed server seconds across the four panels, including warmup and drain. The margin is the deadline minus the slowest interval p95. [Condition totals and realized workload](conditions.csv) · [Per-panel measurements](cells.csv) · [Every interval](quarters.csv)','',
        '## The 7.50 repeat','',
        'The same eight traces were replayed byte for byte. The earlier results and the new results have separate denominators. [Previous study](../2026-12-04-admission-pacing/README.md) · [Matched interval p95s](anchor-repeat.csv)','',
        '| Target work | Earlier pass count | Repeat pass count | Passed both times | Changed outcome |',
        '|---:|---:|---:|---:|---:|'])
    for share in (10,20):
        a=result['reference_repeat'][str(share)]
        lines.append(f"| {share}% | {a['previous_passed']}/16 | {a['repeat_passed']}/16 | {a['passed_both']}/16 | {a['changed']} |")
    lines.extend(['','## Operating range',''])
    for share in (10,20):
        d=decisions[str(share)]
        prefix=d['highest_supported']
        statement=(f"The highest supported tested peak was {fmt_rate(prefix)}." if prefix
                   else 'The tested rates did not establish a lower operating point that passed all checks.')
        if d['first_unsupported']:
            statement+=f" The first tested peak without a consistent pass was {fmt_rate(d['first_unsupported'])}."
        if d['nonmonotonic']:
            statement+=' A higher setting passed despite a lower setting missing the deadline.'
        lines.append(f"- **{share}% target work.** {statement}")
    lines.extend(['','These limits describe four matched square-wave panels. Peak and recovery rates refer to the background waveform before target substitution. The recovery rates were 2.42, 2.51 and 2.60 requests/s. The realized background pressure rates and target output shares are in the condition totals. Generation used one direct 2,048-token sample, the 111,328-token cache, and immediate admission on an L40S. Each panel ran all six settings on the same physical device. [Workload provenance](provenance.json) · [Device assignments](verification.json)','',
        'The independent check recomputed original-offer latencies, target grades, background percentiles and timely throughput from the raw logs. It also rechecked the historical 7.50 background percentiles for 32 matched intervals. [Verification](verification.json) · [Request timings](request-timing.csv.gz) · [Target grades](targets.csv) · [Raw evidence hashes](raw-sources.json)',''])
    suite=root/'cpu-tests-slurm.xml'
    if suite.exists():
        tests=ET.parse(suite).find('.//testsuite')
        if tests is None or any(int(tests.attrib[k]) for k in ('failures','errors','skipped')):
            raise ValueError('Incomplete CPU test suite')
        shutil.copyfile(suite,output/'cpu-tests.xml')
        lines.extend([f"All {tests.attrib['tests']} CPU tests passed. [Test results](cpu-tests.xml)",''])
    if (output/'accounting.json').exists():
        ledger=read(output/'accounting.json')
        lines.extend([f"Slurm recorded {ledger['gpu_hours']:.2f} L40S GPU-hours. [Resource accounting](accounting.json)",''])
    (output/'README.md').write_text('\n'.join(lines))


def finish(study):
    root,output=Path(study['root']),Path(study['curated_output'])
    sys.path.insert(0,str(root/'inputs/source'))
    report_serving(study,output)
    result=read(output/'result.json')
    hardware=check_design(study,output,result)
    anchors=anchor_rows(study,output)
    save_csv(output/'anchor-repeat.csv',anchors)
    conds={(c['load'],c['share']):c for c in result['conditions']}
    decisions,repeats={},{}
    for share in (10,20):
        q=[v for v in anchors if v['share']==share]
        a=dict(previous_passed=sum(v['previous_pass'] for v in q),repeat_passed=sum(v['repeat_pass'] for v in q),
               passed_both=sum(v['previous_pass'] and v['repeat_pass'] for v in q),changed=sum(v['previous_pass']!=v['repeat_pass'] for v in q))
        passes={r:conds[r,share]['passed'] for r in RATES}
        if len(q)!=16 or a['repeat_passed']!=passes['r750']:
            raise ValueError('The repeated reference differs from the 16 matched intervals')
        repeats[str(share)]=a
        decisions[str(share)]=capacity_decision(passes,a['previous_passed'])
    prefixes=[v['highest_supported'] for v in decisions.values()]
    common=min(prefixes,key=RATES.index) if all(prefixes) else None
    result.update(boundary_by_share=decisions,reference_repeat=repeats,highest_common_supported=common)
    write(output/'result.json',result)
    verify(study,output)
    verified=read(output/'verification.json')
    verified.update(panel_hardware=hardware,identical_anchor_traces=len(anchors)//4,historical_interval_checks=len(anchors),
                    anchor_repeat_sha256=sha(output/'anchor-repeat.csv'))
    write(output/'verification.json',verified)
    plot(table(output/'quarters.csv'),read(root/'inputs/protocol.json')['deadline_s'],output/'capacity.png')
    render(study,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    args=parser.parse_args()
    finish(read(args.study))
