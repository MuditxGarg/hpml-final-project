"""Reconstruct all restart outcomes by explicit enumeration of first and second samples."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from math import isclose
from pathlib import Path


HERE = Path(__file__).resolve().parent
PIPELINE = HERE.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
LABELS = PIPELINE / 'tcr_results/main'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    report = json.loads((HERE / 'results.json').read_text())
    files = report['sources']
    assert digest(HERE / 'outcomes.csv') == report['outcomes']
    assert digest(HERE / 'design.md') == files['design']
    for script, key in [('direct_first', 'code'), ('budget_routing', 'routing'), ('allocation_controls', 'allocation')]:
        assert digest(PIPELINE / (script + '.py')) == files[key]
    for folder, key in [('rollouts_nothink_cap', 'direct_raw'), ('rollouts_v2', 'rollouts_v2')]:
        for name, value in files[key].items():
            assert digest(LABELS / folder / name) == value
    split_path = HERE.parent / '2026-12-16-budget-routing/inputs/split.json'
    assert digest(split_path) == files['split']
    split = json.loads(split_path.read_text())
    ids = set(split['fit'] + split['selection'])
    assert len(ids) == 400 and ids.isdisjoint(split['confirmation'])

    def labels(folder, field):
        return {q['id']: q[field] for path in (LABELS / folder).glob('chunk_*.json')
                for q in json.loads(path.read_text()) if q['id'] in ids}

    direct, full = labels('rollouts_nothink_cap', 'samples'), labels('rollouts', 'traces')
    pending = {(q, s) for q in ids for s in report['results']}
    tally = defaultdict(Counter)
    with (HERE / 'outcomes.csv').open() as f:
        for row in csv.DictReader(f):
            q, label = row['question'], row['strategy']
            pending.remove((q, label))
            cap = int(label) if label.isdigit() else 768
            restarts = hits = tokens = pairs = 0
            for i, a in enumerate(direct[q]):
                accept = a['fin'] and a['ft'] <= cap and (label != 'format' or a['key'])
                restarts += int(not accept)
                for j in range(16):
                    if label == 'retry' and j == i:
                        continue
                    pairs += 1
                    tokens += min(cap, a['ft'])
                    if accept:
                        hits += a['ok']
                    elif label == 'retry':
                        sample = direct[q][j]
                        hits += int(sample['fin'] and sample['ft'] <= 2048 and sample['ok'])
                        tokens += min(sample['ft'], 2048)
                    else:
                        t = full[q][j]
                        y = t['b']['2048']
                        hits += y['ok']
                        tokens += min(2048, t['L']) + y['ft']
                    if label == '768' and accept:
                        later = full[q][j]['b']['2048']['ok']
                        tally[label].update(wins=int(a['ok'] and not later), losses=int(later and not a['ok']))
            assert restarts == int(row['restarts'])
            assert isclose(hits / pairs, float(row['accuracy']))
            assert isclose(tokens / pairs, float(row['generated_per_offer']))
            tally[label].update(hits=hits, tokens=tokens, pairs=pairs, restarts=restarts)
    assert not pending
    for label, total in tally.items():
        r = report['results'][label]
        assert isclose(total['hits'] / total['pairs'], r['accuracy']['value'])
        assert isclose(total['tokens'] / total['pairs'], r['mean_tokens']['value'])
        assert isclose(total['restarts'] / 6400, r['restarted']['value'])
        if label == '768':
            assert isclose(total['wins'] / total['pairs'], r['accepted_wins']['value'])
            assert isclose(total['losses'] / total['pairs'], r['accepted_losses']['value'])
            print('Primary totals across all pairs', total)
    seen = set()
    for file, value in files['replays'].items():
        path = HERE.parent / file
        assert digest(path) == value
        gpu = '4080' if '4080' in file else 'A6000-absolute' if 'absolute' in file else 'A6000'
        score = defaultdict(Counter)
        deep = {}
        rows = [r for r in map(json.loads, path.read_text().splitlines())
                if r['question'] in ids and not r.get('policy') and r['n'] == 1 and r['budget'] in (0, 2048)]
        for r in rows:
            if r['budget']:
                key = (r['question'], r['rate'], r['seed'])
                assert key not in deep
                deep[key] = r
        for r in rows:
            if r['budget']:
                continue
            backup = deep.pop((r['question'], r['rate'], r['seed']))
            use = r['tokens'] > 768
            answer = backup if use else r
            score[gpu + '-' + r['rate']].update(correct=answer['correct'], restarted=int(use),
                                                generated=answer['tokens'] + 768 * int(use), n=1)
        assert not deep
        for name, counts in score.items():
            seen.add(name)
            ref = report['external'][name]
            assert counts['n'] == ref['questions'] * len(ref['seeds'])
            assert all(counts[k] == ref[k] for k in ('correct', 'generated', 'restarted'))
    assert seen == report['external'].keys()
    print('Verified 4,400 question and strategy combinations and all five serving panels.')


if __name__ == '__main__':
    verify()
