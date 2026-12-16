"""Check the public summary and enumerate the single-repetition paired bootstrap."""
from collections import Counter
import hashlib
import json
from math import isclose
from pathlib import Path


HERE = Path(__file__).resolve().parent
LABELS = ('timely', 'late', 'wrong')


def exact_interval(wins, losses, n):
    """n independent draws from the empirical paired differences {-1, 0, 1}."""
    assert 0 <= wins + losses <= n and min(wins, losses) >= 0
    masses = {0: 1.0}
    steps = [(1, wins / n), (-1, losses / n), (0, (n - wins - losses) / n)]
    for _ in range(n):
        new = Counter()
        for x, prob in masses.items():
            for change, frequency in steps:
                new[x + change] += prob * frequency
        masses = new
    assert isclose(sum(masses.values()), 1)
    interval = []
    total = 0
    for value in sorted(masses):
        total += masses[value]
        for q in (0.025, 0.975)[len(interval):]:
            if total >= q:
                interval.append(value / n)
    assert len(interval) == 2
    return interval


def verify():
    if not __debug__:
        raise RuntimeError('Run without -O')
    data = json.loads((HERE / 'first.json').read_text())
    assert data['status'] == 'provisional_first_repetition_only'
    for key, path in [('code', HERE / 'replay.py'),
                      ('reporter', HERE.parents[2] / 'cluster/report_burst_interference.py')]:
        assert data[key] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert data['protocol'] == '38b65573c04c73b64ef07830315929fe0ac40d226d01cd2fb1968f229465c6f6'
    assert data['deadline_s'] == 24.74587801564485
    cells = data['cells']
    pair = data['paired']
    n = pair['unique_questions']
    assert pair['paired_offers'] == n == 296
    arms = (pair['reference'], pair['candidate'])
    assert tuple(cells) == arms == ('mixed2048', 'replicas2')
    changes = {tuple(k.split('_to_')): v for k, v in data['transitions'].items()}
    assert all(a in LABELS and b in LABELS and isinstance(v, int) and v > 0 for (a, b), v in changes.items())
    assert sum(changes.values()) == n
    for index, arm in enumerate(arms):
        cell = cells[arm]['summary']
        phases = cells[arm]['phases']
        assert cell['job'] == '14345111' and cell['group'] == 'capacity-e4-r1'
        assert cell['repetition'] == 1 and cell['window'] == 'old-4'
        assert cell['replicas'] == cell['position'] == index + 1
        assert cell['allocated_gpus'] == 2 and cell['math'] == n
        assert cell['intervals'] == len(phases) == 12
        assert cell['transport_failures'] == cell['preemptions'] == 0
        for i, p in enumerate(phases, start=1):
            assert p['phase'] == f'interval-{i}' and p['arm'] == arm
            assert p['completed'] == p['jobs'] and p['failures'] == 0
            assert p['meets_loose'] == (p['unconditional_p95_s'] <= data['deadline_s'])
            assert 0 <= p['within_loose'] <= p['jobs']
        assert sum(p['meets_loose'] for p in phases) == cell['passed']
        assert max(p['unconditional_p95_s'] for p in phases) == cell['worst_s']
        assert sum(p['jobs'] for p in phases) == cell['background'] == 1886
        assert sum(p['within_loose'] for p in phases) == cell['timely_background']
        marginal = Counter()
        for labels, count in changes.items():
            marginal[labels[index]] += count
        assert marginal['timely'] == cell['timely_math']
        assert n - marginal['wrong'] == cell['correct_math']
        assert cell['delivered'] == cell['timely_math'] + cell['timely_background']
        for kind, count in [('active', index + 1), ('reserved', 2)]:
            seconds = cell['wall_s'] * count
            assert cell[f'{kind}_gpu_s'] == seconds
            rate = 3600 * cell['timely_math'] / seconds
            assert isclose(cell[f'timely_math_per_{kind}_gpu_hour'], rate)
        assert isclose(cell['deliveries_per_gpu_hour'], 3600 * cell['delivered'] / cell['active_gpu_s'])
    for outcome, good in [('timely', {'timely'}), ('correct', {'timely', 'late'})]:
        wins = sum(v for (a, b), v in changes.items() if a not in good and b in good)
        losses = sum(v for (a, b), v in changes.items() if a in good and b not in good)
        assert (wins - losses) / n == pair[outcome]['difference']
        interval = exact_interval(wins, losses, n)
        print(outcome, 'wins', wins, 'losses', losses, 'exact paired bootstrap interval', interval,
              'sampled', pair[outcome]['ci95'])
    print('Verified 24 interval summaries and 296 pairs in repetition one.')


if __name__ == '__main__':
    verify()
