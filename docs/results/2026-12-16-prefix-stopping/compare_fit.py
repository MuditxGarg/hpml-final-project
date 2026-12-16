"""Replay a CPU refit and distinguish numerical changes from different stop decisions."""
import argparse
import csv
import gzip
import json
import math
from pathlib import Path

from verify import HERE, sha, verify


def read(directory):
    result = json.loads((directory / 'predictions.json').read_text())
    path = directory / 'predictions.csv.gz'
    assert result['predictions'] == sha(path)
    with gzip.open(path, 'rt') as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6400
    return result, rows


def compare(directory):
    verify(directory)
    ref, original = read(HERE)
    fit, fresh = read(directory)
    for k in ('sources', 'questions', 'lanes', 'draws', 'seed'):
        assert ref[k] == fit[k], f'Not the same experiment: {k}'
    assert ref['results'].keys() == fit['results'].keys()
    choices = {k: 0 for k in ref['results']}
    score_count, max_abs = 0, 0.
    for a, b in zip(original, fresh):
        assert a.keys() == b.keys()
        for k in a:
            if k in ('question', 'lane', 'fold'):
                assert a[k] == b[k]
            elif k in choices:
                choices[k] += int(a[k] != b[k])
            elif a[k] != b[k]:
                assert a[k] and b[k]
                gap = abs(float(a[k]) - float(b[k]))
                assert math.isfinite(gap)
                score_count += int(gap > 0)
                max_abs = max(max_abs, gap)
    metrics = {}
    for name, r in ref['results'].items():
        other = fit['results'][name]
        if other != r:
            metrics[name] = {k: [r[k], other[k]] for k in ('correct', 'thinking', 'generated')}
    return dict(original=ref['predictions'], refit=fit['predictions'],
                refit_report=sha(directory / 'predictions.json'), versions=fit['versions'],
                changed_scores=score_count, largest_score_change=max_abs, changed_actions=choices,
                changed_results=metrics, identical_results=ref['results'] == fit['results'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--describe-only', action='store_true', help='Record a sensitivity run with changed choices')
    args = parser.parse_args()
    result = compare(args.directory)
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.output:
        with args.output.open('x') as f:
            json.dump(result, f, indent=2, allow_nan=False)
            f.write('\n')
    if not args.describe_only and (not result['identical_results'] or any(result['changed_actions'].values())):
        raise SystemExit('A decision or reported result differs from the archive')
