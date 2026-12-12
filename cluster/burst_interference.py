"""Freeze 5.00 reference-rate workloads, server configuration and all conditional orders."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from controller_study import read, sha, verify_bundle, write
from report_capacity_confirmation import read_csv


def require(test, description):
    if not test:
        raise ValueError(description)


def background_trace(trace):
    events = [e for e in trace['events'] if e['stream'] == 'background']
    require(all(e['measured'] or e['stream'] == 'background' for e in trace['events']), 'Warmup contains MATH')
    return dict(trace, target_count=0, target_rate=0, predicted_target_share=0, events=events)


def groups():
    rows = {}
    def add(stage, name, window, rep, arms):
        rows[name] = dict(stage=stage, window=window, repetition=rep, arms=arms,
                          gpus=2 if 'replicas2' in arms else 1)
    for n, order in ((3,['mixed2048','background','mixed1536']), (4,['mixed1536','mixed2048','background'])):
        for rep in (1,2):
            add('primary', f'primary-e{n}-r{rep}', f'old-{n}', rep, order if rep==1 else order[::-1])
            deferrals = ['queue-delay','blind-delay']
            add('deferral', f'deferral-e{n}-r{rep}', f'old-{n}', rep, deferrals if (n+rep)%2==0 else deferrals[::-1])
        add('repeat', f'repeat-e{n}-r3', f'old-{n}', 3, [order[1],order[2],order[0]])
    for n in range(1,5):
        order = ['mixed2048','mixed1536']
        add('confirmation', f'confirmation-e{n}', f'new-{n}', 1, order if n%2 else order[::-1])
    for rep in (1,2):
        order = ['mixed2048','replicas2']
        add('capacity', f'capacity-e4-r{rep}', 'old-4', rep, order if rep==1 else order[::-1])
    return rows


def prepare(study):
    root, parent, dest = (Path(study[k]) for k in ('root','parent','output'))
    previous = read(parent/'protocol.json')
    parent_hash = sha(parent/'protocol.json')
    require(parent_hash == read(parent/'input-check.json')['protocol_sha256'] and
            all(s['protocol_sha256']==parent_hash for s in read(parent/'verified-results/decision.json')['stages'])
            and sha(parent/'source-arrivals.csv.gz') == previous['schedule_sha256'], 'Parent study identity changed')
    verify_bundle(root/'code')
    inp = root/'inputs'
    inp.mkdir()
    common = parent/'old-4-r500-rep2/inputs'
    shutil.copytree(common/'source', inp/'source', ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copyfile(dest/'design.md', inp/'design.md')
    by_name = {l['lane']:l for l in previous['lanes']}
    registered = {}
    clock = read_csv(parent/'source-arrivals.csv.gz')
    for window in ('old-3','old-4','new-1','new-2','new-3','new-4'):
        family, number = window.split('-')
        template = f'old-{number}-r500-rep2' if family=='old' else f'new-{number}-r550'
        path = parent/template/'inputs'
        verify_bundle(path)
        old = by_name[template]
        require(sha(path/'SHA256.json') == old['input_sha256'], 'Parent lane seal changed')
        files = read(path/'SHA256.json')
        require(all(sha(inp/name)==h for name,h in files.items() if name.startswith('source/')),
                'Inherited client code differs between excerpts')
        w = inp/window
        w.mkdir()
        for name in ('questions.json','calibration.json','gold.json','protocol.json'):
            shutil.copyfile(path/name,w/name)
        trace_path, = (path/'traces').glob('*.json')
        rate = 'r500' if family=='old' else 'r550'
        require(sha(trace_path)==old['trace_sha256'][rate], 'Parent trace hash changed')
        trace = read(trace_path)
        rows = {int(r['source_row']):r for r in clock if r['family']==family and r['excerpt']==number and r['stream_r500']}
        if family=='new':
            events = [e for e in trace['events'] if not e['measured'] or e['source_row'] in rows]
            orig = parent/f'original-{number}-r500'/'inputs'
            verify_bundle(orig)
            orig_path, = (orig/'traces').glob('*.json')
            require(sha(orig_path)==by_name[f'original-{number}-r500']['trace_sha256']['r500'], 'Original panel changed')
            baseline = read(orig_path)
            def payload(e):
                return {k:v for k,v in e.items() if k not in ('at_s','source_row','phase')}
            require([payload(e) for e in events]==[payload(e) for e in baseline['events']], 'Held-out payloads changed')
            trace = dict(baseline, recorded_source=trace['recorded_source'], events=events)
            write(w/'mixed.json',trace)
        else:
            shutil.copyfile(trace_path,w/'mixed.json')
        full = [e for e in trace['events'] if e['measured']]
        require(len(full)==len(rows) and len({e['id'] for e in full})==len(rows), 'Frozen offer membership differs')
        for e in full:
            r = rows[e['source_row']]
            require((e['at_s'],e['phase'],e['stream'],e['id'])==(float(r['offer_s']),r['phase'],r['stream_r500'],r['event']),
                    'An arrival differs from the preregistered 5.00 schedule')
        bg = background_trace(trace)
        if family=='old':
            write(w/'background.json',bg)
            other = parent/f'old-{number}-r500-rep1'/'inputs/traces'/trace_path.name
            require(sha(other)==sha(w/'mixed.json'), 'Replicates differ')
        cfg, questions, gold = read(w/'protocol.json'),read(w/'questions.json'),read(w/'gold.json')
        qs = [e['question_id'] for e in full if e['stream']=='target']
        require(len(qs)==len(set(qs)) and set(qs)<=set(gold) and set(qs)<={q['id'] for q in questions}, 'MATH panel changed')
        require((trace['warmup_s'],trace['duration_s'],cfg['cache_tokens'],cfg['target_cap'])==(45,600,111328,2048)
                and cfg['deadline_s']==previous['deadline_s'], 'Serving configuration or duration changed')
        registered[window]=dict(seed=trace['seed'], mixed_sha256=sha(w/'mixed.json'),
                                background_sha256=sha(w/'background.json') if family=='old' else None,
                                measured_offers=len(full), math=len(qs), background=len(full)-len(qs),
                                source=trace['recorded_source'], parent_input_sha256=old['input_sha256'])
    write(inp/'SHA256.json',{str(f.relative_to(inp)):sha(f) for f in sorted(inp.rglob('*')) if f.is_file()})
    verify_bundle(inp)
    spec = dict(registered_utc=datetime.now(timezone.utc).isoformat(), parent_protocol_sha256=parent_hash,
                design_sha256=sha(inp/'design.md'), inputs_sha256=sha(inp/'SHA256.json'), code_sha256=sha(root/'code/SHA256.json'),
                deadline_s=previous['deadline_s'], reference_peak_rps=5., start_limit=20, windows=registered,
                groups=groups(), hold_s=4., hold_fraction=1/3, max_signal_age_s=5, bootstrap_draws=10000,
                bootstrap_seed=20262309, quality_margin=-.05)
    write(root/'protocol.json',spec)
    write(root/'input-check.json',dict(status='verified',protocol_sha256=sha(root/'protocol.json'),
          windows=registered, original_offer_clocks=True, exact_primary_repeats=True, held_out_payloads_matched=True))
    for name in ('protocol.json','input-check.json'):
        shutil.copyfile(root/name,dest/name)
    print('Six arrival windows verified. Primary runs reuse the exact archived 5.00 input.',flush=True)


def frozen(study):
    root = Path(study['root'])
    protocol = read(root/'protocol.json')
    require(read(root/'input-check.json')['protocol_sha256']==sha(root/'protocol.json') and
            protocol['inputs_sha256']==sha(root/'inputs/SHA256.json') and
            protocol['code_sha256']==sha(root/'code/SHA256.json'), 'Frozen registration changed')
    verify_bundle(root/'inputs')
    verify_bundle(root/'code')
    return root,protocol


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    prepare(read(parser.parse_args().study))
