"""Recover the public five-seed A100 square-wave run and audit its scores and transition telemetry."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


GROUP = 'a100-tv-20261202-matched'
SUMMARY = 'df3da7ef5ee012a0'
TABLES = ('actions', 'paired_differences', 'phase_actions')
PROJECT = 'project(name:"latte",entityName:"hpml-final-project-team24")'
FIXED = ('(1,0)', '(4,0)', '(1,2048)')


def require(test, message):
    if not test:
        raise ValueError(message)


def query(field):
    payload = json.dumps({'query': '{' + PROJECT + '{' + field + '}}'}).encode()
    req = Request('https://api.wandb.ai/graphql', data=payload, headers={'Content-Type':'application/json'})
    with urlopen(req, timeout=30) as response:
        data = json.load(response)
    require(not data.get('errors'), str(data.get('errors')))
    return data['data']['project']


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def fetch(dest):
    group_filter = json.dumps(json.dumps({'group':GROUP}))
    group = query(f'runs(first:100,filters:{group_filter}) {{edges {{node {{name displayName state}}}} pageInfo {{hasNextPage}}}}')['runs']
    records = [r['node'] for r in group['edges']]
    require(not group['pageInfo']['hasNextPage'] and len(records)==32 and
            any(r['name']==SUMMARY and r['state']=='finished' for r in records), 'Incomplete archived experiment')
    summary = query(f'run(name:"{SUMMARY}") {{displayName config summaryMetrics files(first:100) {{edges {{node {{name directUrl}}}}}}}}')['run']
    require(summary['displayName']==GROUP+'/summary', 'Unexpected summary')
    config = {k:v['value'] for k,v in json.loads(summary['config']).items() if k!='_wandb'}
    metrics = json.loads(summary['summaryMetrics'])
    files = {f['node']['name']:f['node']['directUrl'] for f in summary['files']['edges']}
    data, receipts = {}, {}
    for table in TABLES:
        meta = metrics[table]
        with urlopen(files[meta['path']], timeout=30) as response:
            raw = response.read()
        require(hashlib.sha256(raw).hexdigest()==meta['sha256'], f'{table} differs from the original upload')
        data[table+'.table.json'] = raw
        receipts[table] = {k:meta[k] for k in ('path','sha256','nrows')}

    def cell(record):
        name, run = record['displayName'], record['name']
        monitored = name.endswith(('-P-kv-switch','-N1-B0'))
        # Fetch every history step at this cell length. Check that no downsampling occurred.
        fields = 'config summaryMetrics' + (' history(samples:2000)' if monitored else '')
        details = query(f'run(name:"{run}") {{{fields}}}')['run']
        cfg = {k:v['value'] for k,v in json.loads(details['config']).items()}
        arm = cfg['policy'] or f"({cfg['n']},{cfg['budget']})"
        scored = {k.removeprefix('scored/'):v for k,v in json.loads(details['summaryMetrics']).items()
                  if k.startswith('scored/')}
        require(cfg['hardware']==config['hardware'] and cfg['git_commit']==config['git_commit'] and
                cfg['seed']==scored['seed'] and cfg['rate_label']=='square', f'Cell differs from summary: {name}')
        history = [json.loads(s) for s in details.get('history',[])]
        if monitored:
            require(history and [r['_step'] for r in history]==list(range(len(history))) and
                    history[-1]['time_s'] >= config['schedules']['square'][-1]['end_s'],
                    f'Incomplete history for {name}')
        samples = [[r['time_s'], r['kv_cache_usage']] for r in history if r.get('kv_cache_usage') is not None]
        return dict(run=run,name=name,upload_state=record['state'],arm=arm,scored=scored,kv_samples=samples)

    with ThreadPoolExecutor(max_workers=4) as pool:
        cells = list(pool.map(cell, sorted((r for r in records if r['name']!=SUMMARY), key=lambda r:r['displayName'])))
    data['cells.json'] = encode(cells)
    data['source.json'] = encode(dict(summary=SUMMARY, group=GROUP, project='hpml-final-project-team24/latte',
        config=config, tables=receipts, flagged_power_cells=metrics['power_cells_flagged'],
        unknown_power_cells=metrics['power_cells_unknown']))
    with ZipFile(dest,'x') as archive:
        for name, raw in sorted(data.items()):
            info = ZipInfo(name, (2026,12,2,0,0,0))
            info.external_attr = 0o100644 << 16
            archive.writestr(info,raw,compress_type=ZIP_DEFLATED,compresslevel=9)


def first_crossings(samples, boundary, limit):
    """Approximate the rule from the archived integer-second samples; retain the state at the boundary."""
    require(samples and all(b[0]>a[0] for a,b in zip(samples,samples[1:])), 'Malformed KV history')
    crossings = {'instantaneous':None, 'mean_60s':None}
    for index, (second, usage) in enumerate(samples):
        if second < boundary:
            continue
        window = [v for t,v in samples[max(0,index-60):index+1] if t >= second-60]
        for key,value in [('instantaneous',usage),('mean_60s',sum(window)/len(window))]:
            if crossings[key] is None and value >= limit:
                crossings[key] = second-boundary
    return crossings


def analyze(archive_path):
    with ZipFile(archive_path) as archive:
        source, cells = (json.loads(archive.read(name+'.json')) for name in ('source','cells'))
        tables = {}
        for key in TABLES:
            raw = archive.read(key+'.table.json')
            meta = source['tables'][key]
            require(hashlib.sha256(raw).hexdigest()==meta['sha256'], f'Archive checksum differs for {key}')
            table = json.loads(raw)
            require(len(table['data'])==meta['nrows'], 'Table row count differs')
            tables[key] = [dict(zip(table['columns'],r,strict=True)) for r in table['data']]
    config = source['config']
    phases = config['schedules']['square']
    seeds = config['arguments']['seeds']
    cutoff = next(p['rules'][0]['kv_mean_below'] for p in config['policies'] if p['name']=='kv-switch')
    arms = [*FIXED,'kv-switch','kv-ladder']
    require(len(seeds)==5 and len(cells)==31 and config['blocks_scored']==[f'seed-{s}-square' for s in seeds]
            and [p['rate_label'] for p in phases]==['light','light','contended'], 'Unexpected historical design')
    totals = {arm:Counter() for arm in arms}
    by_seed, transition = {}, {}
    for seed in seeds:
        subset = [c for c in cells if c['scored']['seed']==seed and c['arm']!='(0,0)']
        require(Counter(c['arm'] for c in subset)==Counter(arms), f'Unmatched arms for {seed}')
        by_seed[seed], transition[seed] = {}, {}
        for c in subset:
            arm, s = c['arm'], c['scored']
            require(s['target_jobs']==150, 'Different offered denominator')
            by_seed[seed][arm] = dict(timely_correct=s['target_correct_loose'],eventual_correct=s['target_correct'],
                background_completed_p95_s=s['background_p95_s'], preemptions=s['preemptions'])
            for key in ('target_jobs','target_correct','target_correct_loose','target_gpu_s','background_jobs',
                        'background_within_loose','preemptions'):
                totals[arm][key] += s[key]
            if arm in ('(1,0)','kv-switch'):
                samples = [p for p in c['kv_samples'] if p[0] < phases[-1]['end_s']]
                transition[seed][arm] = first_crossings(samples, phases[-1]['start_s'], cutoff)
    for row in tables['actions']:
        if row['action']=='hindsight-per-phase':
            continue
        counts = totals[row['action']]
        require(counts['target_jobs']==row['jobs'] and
                abs(counts['target_correct_loose']-row['correct_within_loose']*row['jobs']) < 1e-6,
                'Independent cell sum disagrees with summary')
        counts['timely_correct_per_attributed_gpu_s'] = counts['target_correct_loose']/counts['target_gpu_s']
        require(abs(counts['timely_correct_per_attributed_gpu_s']-row['correct_within_loose_per_gpu_s'])<1e-6,
                'Efficiency disagrees with summary')
    gaps = {}
    for row in tables['paired_differences']:
        if row['metric']!='correct_within_loose' or row['minus']!='kv-switch' or row['action'] not in FIXED:
            continue
        gaps[row['action']] = dict(switch_minus_fixed=-row['difference'], ci95=[-row['high'],-row['low']])
    require(set(gaps)==set(FIXED), 'Missing paired comparisons')
    phases_by_arm = {}
    for r in tables['phase_actions']:
        phases_by_arm.setdefault(r['action'],{})[r['phase_rate']] = dict(offers=r['jobs'],
            timely_correct=round(r['jobs']*r['correct_within_loose']),eventual_correct=round(r['jobs']*r['accuracy']))
    return dict(summary_run=SUMMARY,git_commit=config['git_commit'],latency_targets_s=config['latency_targets_s'],
                schedules=config['schedules'],bootstrap=config['definitions']['ci95'],
                totals=totals,switch_minus_fixed=gaps,by_phase=phases_by_arm,by_seed=by_seed,
                seconds_from_transition_to_threshold=transition,flagged_power_cells=source['flagged_power_cells'],
                unknown_power_cells=source['unknown_power_cells'],
                unfinished_tracker_uploads=[c['name'] for c in cells if c['upload_state']!='finished'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--fetch',action='store_true',help='Download public source records into a new ZIP')
    parser.add_argument('--output',type=Path,help='Write the offline reconstruction as JSON')
    args = parser.parse_args()
    if args.fetch:
        fetch(args.archive)
    reconstructed = encode(analyze(args.archive))
    if args.output:
        args.output.write_bytes(reconstructed)
    else:
        print(reconstructed.decode(),end='')
