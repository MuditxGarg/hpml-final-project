"""Check whether pending samples could still change a direct plurality vote."""
import argparse
from collections import Counter
import csv
from functools import lru_cache
import itertools
import json
from pathlib import Path


import numpy as np


WIDTH = 4
EMPTY = 0
PENDING = 5
NO_ANSWER = 4  # Sentinel outside the zero-based sample positions.
SEED = 20270101
WEIGHTS = np.array([1, 6, 36, 216], dtype=np.int32)
DRAWS = 10000
METRICS = ('correct', 'tokens', 'rounds', 'changed', 'lost', 'gained', 'after_two', 'after_three')


def representative(state):
    """Return the earliest original lane carrying the most frequent visible key."""
    counts = Counter(x for x in state if x not in (EMPTY, PENDING))
    if not counts:
        return NO_ANSWER
    return state.index(max(counts, key=counts.get))


@lru_cache(maxsize=None)
def possible(state):
    """At most four distinct labels can appear in a four-way vote."""
    if PENDING not in state:
        return frozenset([representative(state)])
    i = state.index(PENDING)
    return frozenset().union(*(possible(state[:i] + (v,) + state[i+1:]) for v in range(PENDING)))


@lru_cache(maxsize=1)
def tables():
    winner, certain, repeated = [], [], []
    for digits in itertools.product(range(6), repeat=4):
        state = digits[::-1]  # First lane is the low digit.
        i = representative(state)
        winner.append(i)
        certain.append(len(possible(state)) == 1)
        repeated.append(i != NO_ANSWER and state.count(state[i]) >= 2)
    return np.array(winner), np.array(certain), np.array(repeated)


def encode(keys):
    """Assign each nonempty class the position of its first member plus one.

    The labels are only used for equality. No unobserved votes enter the state.
    """
    out = np.zeros_like(keys, dtype=np.int32)
    for j in range(WIDTH):
        label = np.where(keys[:, j] == EMPTY, 0, j + 1)
        for k in range(j):
            label = np.where(keys[:, j] == keys[:, k], out[:, k], label)
        out[:, j] = label
    return out


def parallel_states(digits, times):
    """Observe all simultaneous completions before testing either rule."""
    winner, certain, repeated = tables()
    ordered = np.sort(times, axis=1)
    end = ordered[:, -1]
    final = winner[digits @ WEIGHTS]
    safe_time, fast_time, fast_lane = end.copy(), end.copy(), final.copy()
    # No single completion can decide four votes. Overwrite with earlier stops.
    for t in (ordered[:, 2], ordered[:, 1]):
        code = np.where(times <= t[:, None], digits, PENDING) @ WEIGHTS
        safe = certain[code]
        if np.any(winner[code][safe] != final[safe]):
            raise ValueError('Certified answer changed')
        safe_time[safe] = t[safe]
        fast = repeated[code]
        fast_time[fast] = t[fast]
        fast_lane[fast] = winner[code][fast]
    return final, safe_time, fast_time, fast_lane


def panel(samples, draws):
    """Exact sums on an ordered list of four-lane draws for one question."""
    if len(samples) < 4 or draws.ndim != 2 or draws.shape[1] != 4 or not len(draws):
        raise ValueError('Need nonempty four-lane draws')
    keys = {}
    labels = [keys.setdefault(a['key'], len(keys) + 1) if a['key'] else 0 for a in samples]
    lengths = np.array([a['ft'] for a in samples], dtype=np.int32)
    if np.any(lengths <= 0) or np.any(lengths > 2048) or any(a['ok'] and not a['key'] for a in samples):
        raise ValueError('Bad direct sample')
    digits = encode(np.asarray(labels)[draws])
    times = lengths[draws]
    grades = np.array([bool(a['ok']) for a in samples])[draws]
    grades = np.column_stack((grades, np.zeros(len(draws), dtype=bool)))
    index = np.arange(len(draws))
    winner, certain, _ = tables()
    final, stop, early, early_lane = parallel_states(digits, times)
    full_grade = grades[index, final]
    rows = {}

    def record(name, lane, tokens, rounds, completed):
        ok = grades[index, lane]
        values = (ok, tokens, rounds, lane != final, full_grade & ~ok, ok & ~full_grade,
                  completed == 2, completed == 3)
        rows[name] = {k: int(np.sum(v, dtype=np.int64)) for k, v in zip(METRICS, values)}

    prefix = np.cumsum(digits * WEIGHTS, axis=1)
    for size in range(1, 5):
        lane = winner[prefix[:, size-1]]
        record(f'fixed{size}', lane, times[:, :size].sum(axis=1), times[:, :size].max(axis=1),
               np.full(len(draws), size))

    for name, delay in [('parallel', 0), ('delay32', 32), ('delay128', 128)]:
        charged = np.minimum(times, stop[:, None] + delay)
        record(name, final, charged.sum(axis=1), stop, (times <= stop[:, None]).sum(axis=1))
    record('first_repeat', early_lane, np.minimum(times, early[:, None]).sum(axis=1),
           early, (times <= early[:, None]).sum(axis=1))

    codes2 = prefix[:, 1] + PENDING * WEIGHTS[2:].sum()
    codes3 = prefix[:, 2] + PENDING * WEIGHTS[3]
    pair = certain[codes2]
    third = certain[codes3]
    pair_lane = np.where(pair, winner[codes2], final)
    pair_rounds = times[:, :2].max(axis=1) + np.where(pair, 0, times[:, 2:].max(axis=1))
    record('pairs', pair_lane, times[:, :2].sum(axis=1) + np.where(pair, 0, times[:, 2:].sum(axis=1)),
           pair_rounds, np.where(pair, 2, 4))
    serial_lane = np.where(pair, pair_lane, np.where(third, winner[codes3], final))
    serial_tokens = times[:, :2].sum(axis=1) + np.where(pair, 0, times[:, 2]) + np.where(third, 0, times[:, 3])
    record('serial', serial_lane, serial_tokens, serial_tokens, np.where(pair, 2, np.where(third, 3, 4)))
    if any(rows[name]['changed'] for name in ('parallel', 'pairs', 'serial')):
        raise ValueError('A certified rule changed the returned sample')
    return rows


def summarize(all_rows, fixed_names, fixed, n_orders):
    import allocation_controls as ref

    n = len(all_rows)
    draws = np.random.default_rng(SEED).multinomial(n, np.full(n, 1 / n), size=DRAWS)
    weights = np.vstack((np.ones(n), draws)) / n
    values = {name: np.array([[row[name][m] for m in METRICS] for row in all_rows]) / n_orders
              for name in all_rows[0]}
    for width in (1, 2, 4):
        idx = fixed_names.index(f'{width}:0')
        if not np.allclose(values[f'fixed{width}'][:, :2], fixed[:, idx, :], rtol=0, atol=1e-9):
            raise ValueError('Enumerated grade or work differs from independent subset calculation')
    actions = np.concatenate((fixed, values['fixed3'][:, None, :2]), axis=1)
    totals = (weights @ actions.reshape(n, -1)).reshape(len(weights), -1, 2)
    n_grid = len(ref.WIDTHS) * len(ref.old.BUDGETS)
    best_rate = (1000 * totals[:, :n_grid, 0] / totals[:, :n_grid, 1]).max(axis=1)
    results = {}
    four, three = (weights @ values[name] for name in ('fixed4', 'fixed3'))
    for name, detail in values.items():
        panel_stats = weights @ detail
        quality, work, rounds = panel_stats[:, :3].T
        best = ref.frontier(totals, work)
        row = {k: ref.interval(v) for k, v in zip(METRICS, panel_stats.T)}
        row.update(savings=ref.interval(1 - work / four[:, 1]),
                   round_savings=ref.interval(1 - rounds / four[:, 2]),
                   accuracy_gap_four=ref.interval(quality - four[:, 0]),
                   accuracy_gap_three=ref.interval(quality - three[:, 0]),
                   extra_tokens_three=ref.interval(work - three[:, 1]),
                   efficiency=ref.interval(1000 * quality / work),
                   efficiency_gap=ref.interval(1000 * quality / work - best_rate),
                   frontier=float(best[0]), frontier_gap=ref.interval(quality - best))
        results[name] = row
    primary = results['parallel']
    passed = (primary['changed']['value'] == 0 and primary['savings']['value'] >= .25
              and primary['frontier_gap']['ci95'][0] > 0)
    return dict(results=results, parallel_screen=passed, fixed={name: dict(correct=p, tokens=t)
                for name, (p, t) in zip([*fixed_names, '3:0'], totals[0])})


def run(output):
    import allocation_controls as ref
    import budget_routing as old

    if output.exists():
        raise FileExistsError(output)
    study = old.REPORTS / '2026-12-16-vote-cancellation'
    questions, _, labels = old.inputs(None)
    fixed_names, fixed = ref.fixed_table(questions, old.outcomes(questions))
    orders = np.asarray(list(itertools.permutations(range(16), 4)), dtype=np.int32)
    all_rows = []
    for i, q in enumerate(questions):
        if i % 50 == 0:
            print('Enumerating question', i + 1, flush=True)
        answers = [t['b']['0'] for t in q['traces']]
        all_rows.append(panel(answers, orders))
    report = summarize(all_rows, fixed_names, fixed, len(orders))
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'questions.csv'
    with path.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['question', 'policy', *METRICS], lineterminator='\n')
        writer.writeheader()
        for q, results in zip(questions, all_rows):
            for name, metrics in results.items():
                writer.writerow(dict(question=q['id'], policy=name, **metrics))
    report.update(questions=len(questions), orders_per_question=len(orders), seed=SEED, resamples=DRAWS,
                  numpy=np.__version__, sources=dict(rollouts_v2=labels, split=old.digest(old.STUDY / 'inputs/split.json'),
                  code=old.digest(Path(__file__)), design=old.digest(study / 'design.md'),
                  allocation=old.digest(Path(ref.__file__)), routing=old.digest(Path(old.__file__)),
                  totals=old.digest(path)))
    (output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    for name, row in report['results'].items():
        print(name, *(round(row[k]['value'], 6) for k in ('correct', 'tokens', 'rounds', 'savings', 'frontier_gap')))
    print('Passed primary screen', report['parallel_screen'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
