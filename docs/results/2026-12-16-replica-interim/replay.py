"""Read only the completed first repetition. Never run or replace the registered stage decision."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOCOL = '38b65573c04c73b64ef07830315929fe0ac40d226d01cd2fb1968f229465c6f6'
NAME = 'capacity-e4-r1'
JOB = '14345111'
ARMS = ('mixed2048', 'replicas2')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def label(g):
    return 'timely' if g['timely'] else 'late' if g['correct'] else 'wrong'


def replay(root):
    if not __debug__:
        raise RuntimeError('Run without -O')
    assert sha(root / 'protocol.json') == PROTOCOL
    sys.path[:0] = [str(HERE.parents[2] / 'cluster'), str(root / 'inputs/source')]
    import report_burst_interference as study

    spec = study.read(root / 'protocol.json')
    registered = spec['groups'][NAME]
    base = root / 'runs' / NAME / ('job-' + JOB)
    assert registered['arms'] == list(ARMS) and registered['gpus'] == 2
    assert registered['window'] == 'old-4'
    assert study.read(base / 'complete.json') == dict(group=NAME, job=JOB, arms=list(ARMS), gpus=2)
    hardware = study.read(base / 'hardware.json')
    cells, answers, hashes, first_devices = {}, {}, {}, set()
    for index, arm in enumerate(ARMS, 1):
        cell, intervals, grades, _, raw = study.audit_cell(root, spec, NAME, JOB, index, arm, hardware)
        first_devices.add(cell.pop('uuid').split('|')[0])
        assert not cell['transport_failures'] and len(intervals) == 12
        for an in ('active', 'reserved'):
            cell[f'timely_math_per_{an}_gpu_hour'] = 3600 * cell['timely_math'] / cell[f'{an}_gpu_s']
        cells[arm] = dict(summary=cell, phases=intervals)
        answers[arm] = {r['event']: r for r in grades}
        assert len(answers[arm]) == len(grades) == 296
        hashes.update(raw)
    assert len(first_devices) == 1
    one, two = [answers[arm] for arm in ARMS]
    assert one.keys() == two.keys()
    transitions = Counter()
    for event, left in one.items():
        right = two[event]
        assert all(left[k] == right[k] for k in ('question', 'phase', 'prompt'))
        transitions[f'{label(left)}_to_{label(right)}'] += 1
    paired = study.quality([*one.values(), *two.values()], 'replicas2')
    return dict(status='provisional_first_repetition_only', protocol=PROTOCOL, deadline_s=spec['deadline_s'],
                cells=cells, transitions=dict(sorted(transitions.items())), paired=paired,
                inputs={**dict(sorted(hashes.items())),
                        str((base / 'complete.json').relative_to(root)): sha(base / 'complete.json')},
                code=sha(Path(__file__)), reporter=sha(Path(study.__file__)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Archived December 9 cluster run root')
    parser.add_argument('--output', type=Path, required=True, help='A new file outside the registered tree')
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.root.resolve()):
        parser.error('Keep the provisional result outside the registered run')
    result = replay(args.root.resolve())
    with args.output.open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print(result['transitions'], result['paired'])
