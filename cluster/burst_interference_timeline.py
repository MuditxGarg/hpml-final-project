"""Reconstruct the 5.00 reference-load pulse and queue from the audited parent replays."""
import argparse
from collections import Counter, defaultdict
import math
from pathlib import Path

from controller_report import save_csv
from controller_study import read, sha, write
from report_cap_ablation import json_rows


def peak_window(events):
    first = 0
    best = (0, 0)
    for last, event in enumerate(events):
        while event['at_s'] - events[first]['at_s'] >= 10:
            first += 1
        if last - first + 1 > best[1] - best[0]:
            best = (first, last+1)
    return events[best[0]:best[1]]


def timeline(study):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    root, parent, dest = (Path(study[k]) for k in ('root', 'parent', 'output'))
    hashes = read(parent/'stages/repeat500/verification.json')['raw_sha256']
    fig, axes = plt.subplots(3, 2, figsize=(10, 7.6), sharex=True, sharey='row', layout='constrained')
    summaries, table = [], []
    for column, excerpt in enumerate((3, 4)):
        for rep, colour in ((1, '#0072b2'), (2, '#bd6020')):
            lane = parent / f'old-{excerpt}-r500-rep{rep}'
            done, = lane.glob('blocks/*/done.json')
            cell = done.parent / ('job-' + read(done)['job']) / 'immediate'
            paths = [cell/'jobs.jsonl', cell/'server.jsonl']
            if any(sha(p) != hashes[str(p.relative_to(parent))] for p in paths):
                raise ValueError('Archived timeline provenance changed')
            jobs, server = map(json_rows, paths)
            measured = [j for j in jobs if j['measured']]
            peak = peak_window(measured)
            pivot = peak[0]['at_s']
            def bin_at(t):
                return math.floor((t-pivot)/2)*2
            arrivals = Counter(bin_at(j['at_s']) for j in jobs)
            finishes = Counter(bin_at(j['finished_at_s']) for j in jobs if j.get('finished_at_s') is not None)
            waiting, running, queues = defaultdict(list), defaultdict(list), defaultdict(list)
            for row in server:
                m = row.get('metrics', {})
                if 'vllm:num_requests_waiting' in m:
                    waiting[bin_at(row['at_s'])].append(m['vllm:num_requests_waiting'])
                    running[bin_at(row['at_s'])].append(m['vllm:num_requests_running'])
            for j in measured:
                ms = (j.get('server_timing') or {}).get('queue_time_ms')
                if j['stream'] == 'background' and ms is not None and ms >= 0:
                    queues[bin_at(j['at_s'])].append(ms/1000)
            x = list(range(-20, 71, 2))
            rows = [dict(excerpt=excerpt, repetition=rep, start_relative_s=t,
                         measured_start_s=pivot-45+t, arrivals=arrivals[t], completions=finishes[t],
                         waiting_max=max(waiting[t], default=None), running_max=max(running[t], default=None),
                         background_queue_p95_s=sorted(queues[t])[math.ceil(.95*len(queues[t]))-1] if queues[t] else None)
                    for t in x]
            table.extend(rows)
            if rep == 1:
                axes[0,column].step(x, [r['arrivals']/2 for r in rows], where='post', color='#303030', label='Offers')
            axes[0,column].step(x, [r['completions']/2 for r in rows], where='post', color=colour, label=f'Completions {rep}')
            for key, style in (('waiting_max','-'), ('running_max',':')):
                axes[1,column].plot(x, [r[key] for r in rows], style, color=colour, label=f'{key.split("_")[0].title()} {rep}')
            axes[2,column].plot(x, [r['background_queue_p95_s'] for r in rows], color=colour, label=f'Replay {rep}')
            summaries.append(dict(excerpt=excerpt,repetition=rep,peak_start_measured_s=pivot-45,offers=len(peak),
                                  background=sum(e['stream']=='background' for e in peak),target=sum(e['stream']=='target' for e in peak),
                                  peak_waiting=max(r['waiting_max'] or 0 for r in rows),
                                  peak_running=max(r['running_max'] or 0 for r in rows)))
        axes[0,column].set_title(f'Excerpt {excerpt}')
        for ax in axes[:,column]:
            ax.axvspan(0,10,color='#cccccc',alpha=.28)
            ax.grid(axis='y',alpha=.22)
            if excerpt == 4:
                ax.axvline(495-pivot,ls='--',lw=1,color='#666666')
        axes[2,column].set_xlabel('Seconds from start of busiest 10 s')
    for ax, label in zip(axes[:,0], ('Requests/s','Engine requests','Background queue p95 (s)'), strict=True):
        ax.set_ylabel(label)
        ax.legend(fontsize=7,loc='upper right')
    fig.savefig(dest/'burst-timeline.png', dpi=160)
    plt.close(fig)
    save_csv(dest/'burst-timeline.csv',table)
    write(dest/'timeline-summary.json',summaries)
    write(root/'timeline-receipt.json', {p.name:sha(p) for p in (dest/'burst-timeline.png',dest/'burst-timeline.csv',dest/'timeline-summary.json')})
    print(summaries,flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    timeline(read(parser.parse_args().study))
