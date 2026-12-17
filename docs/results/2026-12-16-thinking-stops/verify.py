"""Replay the published decisions and token charges from the original label files."""
from collections import Counter
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path


REPORT = Path(__file__).resolve().parent
PIPELINE = REPORT.parents[2] / 'tcr_pipeline_full/tcr_pipeline'
LABELS = PIPELINE / 'tcr_results/main'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_labels(folder):
    return {q['id']: q for path in sorted((LABELS / folder).glob('chunk_*.json'))
            for q in json.loads(path.read_text())}


def replay(row, models, trace):
    answers = trace['b']
    eligible = []
    for budget in (512, 1024):
        key = answers[str(budget)]['key']
        if budget < trace['L'] and key and key == answers[str(budget // 2)]['key']:
            eligible.append(budget)
    choices = dict(adjacent=min(eligible + [2048]), late_pair=1024 if 1024 in eligible else 2048,
                   triple=1024 if len(eligible) == 2 else 2048)
    for model, info in models.items():
        risks = {b: row[f'{model}_risk_{b}'] for b in (512, 1024)}
        assert [b for b, p in risks.items() if p] == eligible
        limits = info['folds'][int(row['fold'])]['limits']
        for goal, pair in limits.items():
            name = f'{model}_{goal}'
            choices[name] = 2048
            for budget, threshold in zip((512, 1024), pair, strict=True):
                if budget in eligible and threshold > 0 and float(risks[budget]) <= threshold:
                    choices[name] = budget
                    break
    for name, stop in choices.items():
        assert int(row[name]) == stop
    return choices


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O so that the audit checks are enabled')
    report = json.loads((REPORT / 'results.json').read_text())
    assert sha(REPORT / 'held-out.csv.gz') == report['held_out_sha256']
    assert sha(REPORT / 'design.md') == report['sources']['design']
    for name, digest in report['sources']['rollouts_v2'].items():
        assert sha(LABELS / 'rollouts_v2' / name) == digest
    original = read_labels('rollouts')
    direct = read_labels('rollouts_nothink_cap')
    assert len(original) == 500 and original.keys() == direct.keys()
    expected = {(q, i) for q in original for i in range(16)}
    folds = {}
    counts = {name: Counter() for name in report['arms']}
    with gzip.open(REPORT / 'held-out.csv.gz', 'rt') as stream:
        for row in csv.DictReader(stream):
            q, i = row['question'], int(row['trace'])
            expected.remove((q, i))
            assert folds.setdefault(q, int(row['fold'])) == int(row['fold'])
            trace = original[q]['traces'][i]
            sample = direct[q]['samples'][i]
            choices = replay(row, report['models'], trace)
            answers = trace['b']
            for name, count in counts.items():
                if name == 'fixed_0':
                    count['correct'] += int(sample['ok'] and sample['fin'] and sample['ft'] <= 2048)
                    count['generated'] += min(sample['ft'], 2048)
                    continue
                if name in choices:
                    budget = choices[name]
                    for probe in (256, 512, 1024):
                        if probe >= min(budget, trace['L']):
                            break
                        count['generated'] += answers[str(probe)]['ft']
                    delta = answers[str(budget)]['ok'] - answers['2048']['ok']
                    count['lost'] += int(delta < 0)
                    count['gained'] += int(delta > 0)
                else:
                    budget = int(name.removeprefix('fixed_'))
                count['thinking'] += min(budget, trace['L'])
                count['generated'] += min(budget, trace['L']) + answers[str(budget)]['ft']
                count['correct'] += int(answers[str(budget)]['ok'])
    assert not expected and Counter(folds.values()) == {f: 100 for f in range(5)}
    for name, count in counts.items():
        row = report['arms'][name]
        assert all(row[k] == v for k, v in count.items()), name
        assert math.isclose(row['correct_per_1000']['value'], 1000 * count['correct'] / count['generated'])
        assert math.isclose(row['accuracy_gap']['value'], (count['correct'] - counts['fixed_2048']['correct']) / 8000)
        assert math.isclose(row['thinking_saved']['value'], 1 - count['thinking'] / counts['fixed_2048']['thinking'])
    print(f'Verified 8,000 traces and {len(counts)} policies against original and cap-check labels.')


if __name__ == '__main__':
    verify()
