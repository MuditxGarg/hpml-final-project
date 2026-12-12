"""Render the verified pacing experiment for the project results directory."""
import argparse
import csv
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from controller_study import read, sha


ARM = {'immediate':'Immediate', 'pace7250':'7,250 tokens/s', 'pace6500':'6,500 tokens/s'}
PEAK = {'r750':'7.50', 'r798':'7.98'}
LAYOUT = [('r750',10),('r750',20),('r798',10),('r798',20)]


def figure(conditions, deadline, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.ticker import MaxNLocator

    colors = ['#4c5969','#087e83','#c36b32']
    positions = np.arange(len(LAYOUT))
    fig, axes = plt.subplots(1,2,figsize=(9.4,4.0))
    for i,(arm,label) in enumerate(ARM.items()):
        values = [conditions[load,share,arm] for load,share in LAYOUT]
        x = positions + (i-1)*.24
        for ax,field in zip(axes,['max_p95_s','goodput']):
            ax.bar(x,[v[field] if v[field] is not None else np.nan for v in values],
                   width=.21,color=colors[i],label=label)
    axes[0].axhline(deadline,color='#232323',ls='--',lw=1.1,label=f'Deadline {deadline:.2f} s')
    axes[0].set_ylabel('Slowest interval background p95 (s)')
    axes[1].set_ylabel('Timely deliveries / server second')
    for ax in axes:
        ax.spines[['top','right']].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis='y',alpha=.18)
        ax.set_xticks(positions,[PEAK[load]+'\n'+str(share)+'%' for load,share in LAYOUT])
        ax.set_xlabel('Reference peak (requests/s) and target work share')
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    handles,labels=axes[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='upper center',ncol=4,frameon=False,fontsize=9)
    fig.tight_layout(rect=(0,0,1,.90))
    fig.savefig(path,dpi=180,bbox_inches='tight')
    plt.close(fig)


def signed_pp(contrast):
    return f"{100*contrast['value']:+.1f} [{100*contrast['ci95'][0]:+.1f}, {100*contrast['ci95'][1]:+.1f}]"


def render(study):
    root, output = Path(study['root']),Path(study['curated_output'])
    result, check = read(output/'result.json'),read(output/'verification.json')
    if check['status']!='verified' or check['results_sha256']!=sha(output/'result.json'):
        raise ValueError('A verified result is required for publication')
    conditions={(r['load'],r['share'],r['arm']):r for r in result['conditions']}
    contrasts={(r['load'],r['share'],r['arm']):r for r in result['comparisons']}
    with (output/'cells.csv').open() as stream:
        cells=list(csv.DictReader(stream))
    allocations=len({c['job'] for c in cells})
    devices=len({c['uuid'] for c in cells})
    p=read(root/'inputs/protocol.json')
    figure(conditions,p['deadline_s'],output/'pacing.png')
    cpu=root/'cpu-final/cpu-tests-slurm.xml'
    suite=ET.parse(cpu).find('.//testsuite')
    if suite is None or any(int(suite.attrib[k]) for k in ('errors','failures','skipped')):
        raise ValueError('Final CPU suite incomplete')
    shutil.copyfile(cpu,output/'cpu-tests.xml')
    qualified=[c for c in result['comparisons'] if c['qualifies'] and c['load']=='r798']
    lines=['# Admission pacing during sustained peaks','']
    if not qualified:
        lines.append('**Keep immediate release as the serving reference.** Neither pacing rate met the registered criteria at the 7.98 peak at either target share.')
    else:
        winners=', '.join(f"{ARM[c['arm']]} at {c['share']}% target work" for c in qualified)
        lines.append(f'**At a 7.98 peak, {winners} met the registered criteria.**')
    paced_high=[c for c in result['conditions'] if c['load']=='r798' and c['arm']!='immediate']
    checks=sum(c['quarters'] for c in paced_high)
    passed=sum(c['passed'] for c in paced_high)
    downstream=sum(c['after_dispatch_passed'] for c in paced_high)
    lines.extend(['', f'At the 7.98 peak, {passed} of {checks} paced background interval checks passed from the original offer. Starting the clock at dispatch would have shown {downstream} of {checks} passing.'])
    lines.extend(['', f"Four fresh panels produced {result['cells']} runs, {result['targets']:,} target offers on {result['distinct_questions']:,} distinct MATH questions, and {result['background']:,} background offers. Timely throughput counts correct target answers and completed background requests delivered within {p['deadline_s']:.2f} seconds of the original offer. The denominator includes warmup and drain. [Frozen design](design.md) · [Run assignments](protocol.json) · [GPU assignments](execution.json)",
        '', '## End-to-end results','',
        '| Reference peak | Target work | Admission | Intervals passing | Worst background p95 (s) | Timely correct | Eventual correct | Timely background | Timely deliveries/s |',
        '|---:|---:|---|---:|---:|---:|---:|---:|---:|'])
    for load,share in LAYOUT:
        for arm,label in ARM.items():
            c=conditions[load,share,arm]
            worst='∞' if c['max_p95_s'] is None else f"{c['max_p95_s']:.2f}"
            lines.append(f"| {PEAK[load]} | {share}% | {label} | {c['passed']}/{c['quarters']} | {worst} | {c['timely']:,}/{c['target_offers']:,} | {c['correct']:,}/{c['target_offers']:,} | {c['timely_background']:,}/{c['background_offers']:,} | {c['goodput']:.3f} |")
    lines.extend(['','![Worst original-offer background p95 and timely throughput for all twelve conditions](pacing.png)',
        '', '## Matched changes from immediate release','',
        'Accuracy differences and their 95% intervals are in percentage points. The intervals resample matched questions within each of the four measured panels. The goodput range is the smallest and largest observed panel effect. Background rescues and regressions match individual offers by ID. [Panel measurements](cells.csv) · [Target grades](targets.csv)',
        '', '| Peak | Target work | Admission | Timely throughput change | Panel range | Timely accuracy [95% CI] | Eventual accuracy [95% CI] | Background rescued / regressed |',
        '|---:|---:|---|---:|---:|---:|---:|---:|'])
    for load,share in LAYOUT:
        for arm in list(ARM)[1:]:
            c=contrasts[load,share,arm]
            low,upper=c['panel_relative_goodput_range']
            lines.append(f"| {PEAK[load]} | {share}% | {ARM[arm]} | {100*c['relative_goodput']:+.1f}% | {100*low:+.1f}% to {100*upper:+.1f}% | {signed_pp(c['timely_accuracy'])} | {signed_pp(c['eventual_accuracy'])} | {c['rescued_background']:,} / {c['regressed_background']:,} |")
    lines.extend(['','## Where requests waited','',
        'Each request stays in the 50-second interval in which it was originally offered. The dispatch-only check uses the same offers and failures and restarts the clock when a worker sends the request. An extra pass is an interval that misses the actual deadline and passes under this alternative clock. Background waiting percentiles pool the four panels. [All interval measurements](quarters.csv) · [Individual original offers and timestamps](request-timing.csv.gz)',
        '', '| Peak | Target work | Admission | Upstream p95 (s) | Engine queue p95 (s) | Pressure passes | Recovery passes | Dispatch-only passes | Extra passes |',
        '|---:|---:|---|---:|---:|---:|---:|---:|---:|'])
    for load,share in LAYOUT:
        for arm,label in ARM.items():
            c=conditions[load,share,arm]
            queue='unavailable' if c['bg_engine_queue_p95_s'] is None else f"{c['bg_engine_queue_p95_s']:.2f}"
            wait='unavailable' if c['bg_dispatch_p95_s'] is None else f"{c['bg_dispatch_p95_s']:.2f}"
            lines.append(f"| {PEAK[load]} | {share}% | {label} | {wait} | {queue} | {c['pressure_passes']}/8 | {c['recovery_passes']}/8 | {c['after_dispatch_passed']}/16 | {c['extra_dispatch_only_passes']} |")
    fails=sum(c['transport_failures'] for c in result['conditions'])
    transport=(f"All {result['measured_requests']:,} measured offers received a response." if not fails
               else f"There were {fails:,} measured transport failures.")
    lines.extend(['', '## Scope and verification','',
        f'The 7.50 and 7.98 reference peaks describe background offers before substituting real targets for a matched amount of predicted output work. The two recovery rates were 2.60 and 2.76. In each 200-second measurement the high and low periods alternated twice. All policies used Qwen3-1.7B BF16 on an L40S with 111,328 KV tokens, a single direct sample and a 2,048-token target cap. Every three-way comparison ran on one physical GPU with identical arrival times, payloads and generation seeds. Completed comparisons came from {allocations} Slurm allocations using {devices} distinct physical devices. [Actual token shares and background rates](conditions.csv) · [Panel provenance](provenance.json)',
        '', 'The FIFO policies accrued one second of token credit at 7,250 or 6,500 tokens/s. They used the declared background replay length and a fixed 709.3125-token historical estimate for each target. The estimator saw no target outcomes. Production traffic with unknown background lengths, other model sizes and other arrival shapes would require separate measurement.',
        '', f"The raw audit reconstructed all {check['original_interval_checks']} original-offer interval p95s. {transport} The {result['target_statuses'].get('no_answer',0):,} targets without a valid boxed answer counted as misses. All {suite.attrib['tests']} CPU tests passed. [Independent verification](verification.json) · [Raw evidence hashes](raw-sources.json) · [CPU tests](cpu-tests.xml)",
        ''])
    if (output/'accounting.json').exists():
        ledger=read(output/'accounting.json')
        preempted=sum(j['State']=='PREEMPTED' for j in ledger['jobs'].values())
        lines.extend([f"Slurm recorded {ledger['gpu_hours']:.2f} L40S GPU-hours, including {preempted} preempted allocations. Each finished comparison retained all three arms on the same device. [Cluster accounting](accounting.json)",''])
    if not qualified and all(conditions['r750',s,'immediate']['passed']<16 for s in (10,20)):
        low,high=[conditions['r750',s,'immediate']['passed'] for s in (10,20)]
        lines.extend(['## Next experiment','',
            f'With immediate release at 7.50, the 10% and 20% workloads passed {low}/16 and {high}/16 intervals. Measure immediate-release reference peaks of 7.00 and 7.25 requests/s at both shares with the same cache, 2,048-token cap and original-offer deadline. This will narrow the range of loads that can meet the deadline across every panel.',''])
    (output/'README.md').write_text('\n'.join(lines))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    args=parser.parse_args()
    render(read(args.study))
