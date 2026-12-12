"""Publish the verified exact-replay and fresh-panel capacity measurements."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree

from controller_study import read, sha, write


def rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def number(value, digits=2):
    return f'{float(value):.{digits}f}' if value not in ('',None) else '∞'


def accounting(job_ids):
    fields=['JobIDRaw','State','ExitCode','ElapsedRaw','AllocTRES','NodeList','Start','End']
    text=subprocess.check_output(['sacct','-n','-X','-P','-j',','.join(sorted(job_ids)),'-o',','.join(fields)],text=True)
    result = {}
    for line in text.splitlines():
        job = dict(zip(fields,line.split('|')))
        if job['JobIDRaw'] in job_ids:
            result[job['JobIDRaw']] = job
    complete = set(result)==job_ids and all(j['State']=='COMPLETED' and j['ExitCode']=='0:0'
                    and 'gres/gpu:l40s=1' in j['AllocTRES'].lower() for j in result.values())
    return dict(complete=complete, jobs=result, gpu_hours=sum(int(j['ElapsedRaw']) for j in result.values())/3600 if complete else None)


def publish(study, results, destination):
    verification=read(results/'verification.json')
    if verification['status']!='verified' or verification['cells']!=18 or verification['intervals']!=72:
        raise ValueError('A complete and verified confirmation study is required')
    p=read(results/'protocol.json')
    if (p['archived_study']!=study['root'] or sha(destination/'design.md')!=p['design_sha256']
            or read(destination/'input-check.json')!=p['input_verification']):
        raise ValueError('Published design or input registry does not match the measurement')
    suite=ElementTree.parse(destination/'cpu-tests.xml').find('testsuite')
    if suite is None or any(int(suite.attrib[field]) for field in ('failures','errors','skipped')):
        raise ValueError('The CPU test receipt contains missing or failed checks')
    cells=rows(results/'cells.csv')
    quarters=rows(results/'quarters.csv')
    signals=rows(results/'generation-progress.csv')
    host=rows(results/'engine-host-windows.csv')
    exact={r['lane']:r for r in signals if r['lane'].startswith('exact-')}
    conditions=verification['conditions']
    account=accounting({r['job'] for r in cells})
    write(results/'accounting.json',account)
    names=['capacity.png','quarters.csv','conditions.csv','cells.csv','generation-progress.csv','engine-host-windows.csv',
           'request-timing.csv.gz','targets.csv.gz','host-cpu.csv.gz','engine-iterations.csv.gz','raw-sources.json',
           'protocol.json','verification.json','accounting.json']
    for name in names:
        source=results/name
        staged=destination/(name+'.part')
        shutil.copyfile(source,staged)
        staged.replace(destination/name)

    lines=['# L40S confirmation measurements','',
           f"The audit checked **{verification['cells']} fresh server starts, {verification['measured_offers']:,} measured offers "
           f"and {verification['intervals']} background latency intervals**. [Audit receipts](verification.json) · [Registered protocol](protocol.json)",'',
           '## Fresh workload panels','',
           '| Reference peak (requests/s) | Target work | Original passes | Fresh passes | Worst fresh p95 (s) | Margin (s) | Timely correct targets | Timely deliveries/s |',
           '|---:|---:|---:|---:|---:|---:|---:|---:|']
    for c in conditions:
        rate=int(c['load'][1:])/100
        margin=f"{c['margin_s']:+.2f}" if c['margin_s'] is not None else '−∞'
        lines.append(f"| {rate:.2f} | {c['share']}% | {c['previous_passes']}/16 | {c['fresh_passes']}/16 | "
                     f"{number(c['worst_p95_s'])} | {margin} | {c['timely']}/{c['target_offers']} | {c['timely_per_s']:.3f} |")
    passed=[f"{int(c['load'][1:])/100:.2f} at {c['share']}%" for c in conditions if c['confirmed']]
    lines+=['',('Settings that passed every interval in both campaigns were '+', '.join(passed)+'.') if passed else
            'Every tested setting missed at least one interval on fresh workloads.',
            'The cutoff was 24.745878 seconds from the original offer. Throughput counts timely background requests and timely correct target answers per whole-server wall second. '
            '[Every interval](quarters.csv) · [Condition totals](conditions.csv) · [Request timings](request-timing.csv.gz) · [Target scores](targets.csv.gz)',
            '', '![Background p95 for exact replays and fresh workload panels](capacity.png)', '',
            '## The exact 7.25 requests/s replay at 20% target work','',
            'The original run met 2/4 deadlines and paused for 22.1 seconds. Each new pair ran the identical offers on one physical GPU, with a fresh server for each logging mode. '
            '[Original incident](../2026-12-04-immediate-capacity/serving-pause.md) · [Concurrent peer GPU](historical-peer.md)','',
            '| Pair | Logging | Passing intervals | Worst p95 (s) | Longest active flat counter (s) | Longest logged engine step in measurement (ms) |',
            '|---:|---|---:|---:|---:|---:|']
    for pair in p['input_verification']['pairs']:
        for name in pair:
            _, pair_id, mode=name.split('-')
            c,=[r for r in cells if r['lane']==name]
            s=exact[name]
            timing=next((r for r in host if r['lane']==name and r['window']=='measurement'),None)
            ms=number(timing['iteration_max_ms']) if timing and timing['iteration_max_ms'] else '—'
            lines.append(f"| {pair_id} | {'Engine timing' if mode=='timed' else 'Standard'} | {c['passed']}/4 | "
                         f"{number(c['maximum_p95_s'])} | {number(s['longest_flat_s'])} | {ms} |")
    recurred=sum(r['observed_recurrence']=='True' for r in exact.values())
    gaps=sum(int(r['gaps_over_2_5s']) for r in exact.values())
    lines+=['',f"The registered pause of at least 10 seconds recurred in **{recurred}/6 exact replays**. "
            f"The generation monitor recorded {gaps} gaps over 2.5 seconds in those measurement windows. "
            'Native engine durations are reported at millisecond precision. Their API log timestamps have one-second resolution. '
            '[Generation counters](generation-progress.csv) · [Engine and host time by interval](engine-host-windows.csv) · [Native iteration times](engine-iterations.csv.gz) · [Process CPU samples](host-cpu.csv.gz)']
    missed=[r for r in quarters if r['lane'].startswith('fresh-') and r['meets_loose']!='True']
    if missed:
        lines+=['','## Fresh intervals that missed the deadline','',
                '| Panel | Reference peak | Target work | Interval | Background p95 (s) |','|---|---:|---:|---|---:|']
        for r in missed:
            lines.append(f"| {r['seed']} | {int(r['load'][1:])/100:.2f} | {r['share']}% | {r['phase']} ({r['period']}) | {number(r['unconditional_p95_s'])} |")
    lines+=['','## Next experiment','']
    if not all(c['confirmed'] for c in conditions if c['load']=='r700'):
        lines.append('Test a lower common peak, starting at 6.75 requests/s, with the same two target shares and fresh workload panels.')
    elif not all(c['confirmed'] for c in conditions):
        lines.append('Use 7.00 requests/s as the common tested reference. Bracket the 10% operating point between 7.00 and 7.25 with fresh panels.')
    else:
        lines.append('Carry 7.00 requests/s at both target shares and 7.25 at 10% into a longer replay with independent arrival traces. These limits apply to the sampled square-wave workloads.')
    if recurred:
        lines.append('Compare the engine-step, process CPU and GPU timelines for the recurrent stalls before changing the serving policy.')
    else:
        lines.append('Keep lightweight generation and GPU counters during the longer run so that rare pauses can be captured across fresh starts.')
    hours=account['gpu_hours']
    lines+=['','## Reproduction','',
            f"The Slurm allocations used {hours:.2f} L40S GPU-hours. [Job accounting](accounting.json)" if hours is not None else
            'The recorded GPU job IDs and available Slurm accounting records are in the [allocation ledger](accounting.json).',
            '', f"The merged checkout passed {suite.attrib['tests']} CPU tests. The archive retains the individual response bodies and server logs. "
            '[CPU tests](cpu-tests.xml) · [Raw evidence hashes](raw-sources.json) · [Cell results](cells.csv)']
    tmp=destination/'measurements.md.part'
    tmp.write_text('\n'.join(lines)+'\n')
    tmp.replace(destination/'measurements.md')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('verified_results',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    publish(read(args.study),args.verified_results,args.destination)
