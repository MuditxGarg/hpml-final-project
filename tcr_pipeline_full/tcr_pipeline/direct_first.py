"""Replay a direct answer with a fixed time-to-restart decision measured in tokens."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import platform

import numpy as np
import sklearn

import allocation_controls as allocation
import budget_routing as old


STUDY = old.REPORTS / '2026-12-16-direct-first'
CAPS = (256, 512, 640, 768, 896, 1024, 1280, 1536, 2048)
PRIMARY = 768
SEED = 20261231
REPLAYS = {**allocation.REPLAYS, 'A6000-absolute': '2026-12-02-controller-absolute-ladder-a6000/scored.jsonl'}


def weights(n, draws=10000):
    boot = np.random.default_rng(SEED).multinomial(n, np.full(n, 1/n), size=draws)
    return np.vstack((np.ones(n), boot)) / n


def direct_samples(ids, direct):
    paths = sorted((old.ROOT / 'tcr_results/main/rollouts_nothink_cap').glob('chunk_*.json'))
    hashes = {path.name: old.digest(path) for path in paths}
    records = {}
    for path in paths:
        for q in json.loads(path.read_text()):
            if q['id'] in ids:
                if q['id'] in records or len(q['samples']) != old.REPEATS:
                    raise ValueError('Duplicate ID or missing lane')
                records[q['id']] = q['samples']
    samples = [records[q] for q in ids]
    finish = np.array([[bool(a['fin']) for a in row] for row in samples])
    key = np.array([[bool(a['key']) for a in row] for row in samples])
    lengths = np.array([[a['ft'] for a in row] for row in samples])
    hit = np.array([[a['ok'] for a in row] for row in samples])
    if not (np.array_equal(direct[:, :, 0], hit & finish & (lengths <= 2048))
            and np.array_equal(direct[:, :, 1], np.minimum(2048, lengths))):
        raise ValueError('Long-cap archive disagrees with corrected direct labels')
    return lengths, finish, key, hashes


def estimate(direct, full, lengths, finished, cap, retry_direct=False, require_key=None):
    """Integrate over the second-stage draws conditional on question, with a disjoint direct retry."""
    accepted = finished & (lengths <= cap)
    if require_key is not None:
        accepted &= require_key
    if retry_direct:
        if direct.shape[1] < 2:
            raise ValueError('Need an independent direct sample')
        backup = (direct.sum(axis=1, keepdims=True) - direct) / (direct.shape[1] - 1)
    else:
        backup = full.mean(axis=1, keepdims=True)
    interrupted = ~accepted
    first_cost = np.minimum(lengths, cap)
    hit = np.where(accepted, direct[:, :, 0], backup[:, :, 0])
    tokens = first_cost + interrupted * backup[:, :, 1]
    p = full[:, :, 0].mean(axis=1, keepdims=True)
    d = direct[:, :, 0]
    return dict(selected=np.stack([hit.mean(axis=1), tokens.mean(axis=1)], axis=1),
                restarted=interrupted.mean(axis=1), first_cost=first_cost.mean(axis=1),
                accepted_wins=(accepted * d * (1-p)).mean(axis=1),
                accepted_losses=(accepted * (1-d) * p).mean(axis=1),
                accepted_hits=(accepted * d).mean(axis=1), interrupted_direct=(interrupted * d).mean(axis=1),
                interrupted_full=(interrupted * p).mean(axis=1))


def describe(w, data, full, direct, fixed, level):
    avg = allocation.interval
    selected = data['selected']
    totals, ref, simple = w @ selected, w @ full, w @ direct
    reference = allocation.frontier(fixed, totals[:, 1])
    original = fixed[:, :-len(allocation.CAPS)]
    best = (1000 * original[:, :, 0] / original[:, :, 1]).max(axis=1)
    row = allocation.describe(totals)
    restart = w @ data['restarted']
    row.update(saved=avg(1 - totals[:, 1]/ref[:, 1]), gap_full=avg(totals[:, 0] - ref[:, 0]),
               gap_direct=avg(totals[:, 0] - simple[:, 0]), frontier_accuracy=float(reference[0]),
               gap_frontier=avg(totals[:, 0] - reference), efficiency_gap=avg(allocation.rates(totals) - best),
               restarted=avg(restart), first_cost=float(data['first_cost'].mean()),
               restart_headroom=float((.75 * ref[0, 1] - totals[0, 1]) / restart[0]) if restart[0] else None)
    for name in ('accepted_wins', 'accepted_losses'):
        row[name] = avg(w @ data[name])
    row['accepted_accuracy'] = float(data['accepted_hits'].mean() / (1 - restart[0])) if restart[0] < 1 else None
    for name in ('interrupted_direct', 'interrupted_full'):
        row[name] = float(data[name].mean()/restart[0]) if restart[0] else None
    for name, group in [('level_1_3', level <= 3), ('level_4_5', level >= 4)]:
        subset = selected[group].mean(axis=0)
        baseline = full[group].mean(axis=0)
        row[name] = dict(questions=int(group.sum()), accuracy=float(subset[0]),
                         gap_full=float(subset[0] - baseline[0]), saved=float(1 - subset[1]/baseline[1]),
                         restarted=float(data['restarted'][group].mean()))
    passed = row['saved']['value'] >= .25 and row['gap_full']['ci95'][0] >= -.02
    row['quality_cost'] = passed
    row['equal_cost'] = passed and row['gap_frontier']['ci95'][0] > 0
    row['joint'] = passed and row['efficiency_gap']['ci95'][0] > 0
    return row


def serving_panel(records, draws=10000):
    ids = sorted({q for q, _, _ in records})
    seeds = sorted({s for _, s, _ in records})
    if len(seeds) != 3 or len(records) != len(ids) * len(seeds) * 2:
        raise ValueError('Incomplete serving panel')
    direct, full = [np.array([[records[q, s, b] for s in seeds] for q in ids]) for b in (0, 2048)]
    restart = direct[:, :, 1] > PRIMARY
    selected = np.where(restart[:, :, None], full, direct)
    selected[:, :, 1] += PRIMARY * restart
    w = weights(len(ids), draws)
    totals, baseline, simple = [w @ arr.mean(axis=1) for arr in (selected, full, direct)]
    return dict(questions=len(ids), seeds=seeds, restarted=int(restart.sum()),
                correct=int(selected[:, :, 0].sum()), generated=int(selected[:, :, 1].sum()),
                direct=allocation.describe(simple), full=allocation.describe(baseline),
                selected=allocation.describe(totals), gap_full=allocation.interval(totals[:, 0] - baseline[:, 0]),
                saved=allocation.interval(1 - totals[:, 1] / baseline[:, 1]),
                gap_direct=allocation.interval(totals[:, 0] - simple[:, 0]))


def transfer(ids):
    reports = {}
    for name, path in REPLAYS.items():
        rows = defaultdict(dict)
        for line in (old.REPORTS / path).read_text().splitlines():
            r = json.loads(line)
            if r['question'] not in ids or r.get('policy') or r['n'] != 1 or r['budget'] not in (0, 2048):
                continue
            key = r['question'], r['seed'], r['budget']
            if r['status'] not in ('completed', 'no_answer') or r['tokens'] <= 0:
                raise ValueError('Missing serving result')
            if key in rows[r['rate']]:
                raise ValueError('Duplicate serving result')
            rows[r['rate']][key] = r['correct'], r['tokens']
        if not rows:
            raise ValueError('No eligible questions')
        for load, cells in rows.items():
            report = serving_panel(cells)
            if report['questions'] != (62 if name == 'A6000-absolute' else 119):
                raise ValueError('Unexpected question coverage')
            reports[name + '-' + load] = report
    return reports


def run(output):
    if output.exists():
        raise FileExistsError(output)
    questions, _, hashes = old.inputs(None)
    ids = [q['id'] for q in questions]
    level = np.array([q['level'] for q in questions])
    raw = old.outcomes(questions)
    direct, full = raw[:, :, 0], raw[:, :, -1]
    lengths, finish, key, original = direct_samples(ids, direct)
    names, fixed = allocation.fixed_table(questions, raw)
    w = weights(len(ids))
    all_fixed = (w @ fixed.reshape(len(ids), -1)).reshape(len(w), -1, 2)
    results = {}
    by_question = {}
    for label, cap in [*((str(c), c) for c in CAPS), ('format', PRIMARY), ('retry', PRIMARY)]:
        data = estimate(direct, full, lengths, finish, cap, label == 'retry', key if label == 'format' else None)
        report = describe(w, data, full.mean(axis=1), direct.mean(axis=1), all_fixed, level)
        results[label] = report
        by_question[label] = data
        print(label, report['accuracy']['value'], report['gap_full']['ci95'], report['saved']['value'],
              report['gap_frontier']['ci95'], flush=True)
    external = transfer(set(ids))
    output.mkdir(parents=True, exist_ok=False)
    csv_path = output / 'outcomes.csv'
    with csv_path.open('x', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['question', 'strategy', 'restarts', 'accuracy', 'generated_per_offer'])
        for i, q in enumerate(ids):
            for label, data in by_question.items():
                writer.writerow([q, label, round(old.REPEATS * data['restarted'][i]), *data['selected'][i]])
    summary = dict(questions=len(ids), repetitions=old.REPEATS, primary=PRIMARY, draws=10000, seed=SEED,
                   results=results, external=external, fixed={k: list(map(float, v)) for k, v in
                                                             zip(names, fixed.mean(axis=0))},
                   sources=dict(rollouts_v2=hashes, direct_raw=original, split=old.digest(old.STUDY / 'inputs/split.json'),
                                replays={path: old.digest(old.REPORTS / path) for path in REPLAYS.values()},
                                code=old.digest(Path(__file__)), design=old.digest(STUDY / 'design.md'),
                                allocation=old.digest(Path(allocation.__file__)), routing=old.digest(Path(old.__file__))),
                   outcomes=old.digest(csv_path),
                   versions=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))
    (output / 'results.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
