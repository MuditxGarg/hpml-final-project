"""Finite-archive bounds for early return from one shared reasoning stream."""
import argparse
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REPORTS = ROOT.parents[1] / 'docs/results'
STUDY = REPORTS / '2026-12-16-prefix-stopping'
SPLIT = REPORTS / '2026-12-16-budget-routing/inputs/split.json'
CHECKS = (256, 512, 1024)
FULL = 2048
MODES = ('correct_exits', 'no_lost', 'any')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    split = json.loads(SPLIT.read_text())
    ordered = split['fit'] + split['selection']
    sealed = split['confirmation']
    if len(set(ordered)) != 400 or len(ordered) != 400 or len(sealed) != 100 or len(set(ordered + sealed)) != 500:
        raise ValueError('Question panel overlap or missing IDs')
    hashes = json.loads((REPORTS / '2026-12-16-thinking-stops/results.json').read_text())['sources']['rollouts_v2']
    rows = {}
    for name, expected in sorted(hashes.items()):
        path = ROOT / 'tcr_results/main/rollouts_v2' / name
        if digest(path) != expected:
            raise ValueError(f'Changed input {path}')
        for r in json.loads(path.read_text()):
            if r['id'] not in ordered:
                continue
            if r['id'] in rows or len(r['traces']) != 16:
                raise ValueError('Missing or duplicate samples')
            rows[r['id']] = r['traces']
    return [t for q in ordered for t in rows[q]], hashes


@dataclass(frozen=True)
class Exit:
    budget: int
    hit: int
    thinking: int
    generated: int

    @property
    def wrong_exit(self):
        return self.budget < FULL and not self.hit


def options(trace, schedule, skip=False):
    """The last option is always full fallback with all earlier scheduled checks charged."""
    rows = []
    cost = 0
    length = min(trace['L'], FULL)
    for b in schedule:
        if b >= length:
            break
        a = trace['b'][str(b)]
        if a['key']:
            rows.append(Exit(b, int(a['ok']), b, b + cost + a['ft']))
        if not skip:
            cost += a['ft']
    final = trace['b'][str(FULL)]
    rows.append(Exit(FULL, int(final['ok']), length, length + cost + final['ft']))
    return rows


def totals(selection, full):
    hits = sum(x.hit for x in selection)
    generated = sum(x.generated for x in selection)
    thinking = sum(x.thinking for x in selection)
    return dict(correct=hits, accuracy=hits / len(selection), generated=generated, thinking=thinking,
                saved_generated=1 - generated / sum(x.generated for x in full),
                saved_thinking=1 - thinking / sum(x.thinking for x in full),
                correct_per_1000=1000 * hits / generated, wrong_early=sum(x.wrong_exit for x in selection),
                lost=sum(x.hit < y.hit for x, y in zip(selection, full)),
                gained=sum(x.hit > y.hit for x, y in zip(selection, full)),
                stops=dict(sorted(Counter(x.budget for x in selection).items())))


def optimum(rows, full, minimum, mode):
    """Find the cheapest realization of each possible success count without enumerating paths jointly."""
    if mode not in MODES:
        raise ValueError(mode)
    initial, changes = [], []
    for i, choices in enumerate(rows):
        best = {}
        for x in choices:
            if x.wrong_exit and (mode == 'correct_exits' or (mode == 'no_lost' and full[i].hit)):
                continue
            if x.hit not in best or x.generated < best[x.hit].generated:
                best[x.hit] = x
        initial.append(best[min(best)])
        if len(best) == 2:
            changes.append((best[1].generated - best[0].generated, i, best[1]))
    hits = sum(x.hit for x in initial)
    cost = sum(x.generated for x in initial)
    candidates = []
    changes.sort()
    if hits >= minimum:
        candidates.append((hits, cost, 0))
    for k, (delta, _, _) in enumerate(changes, 1):
        hits += 1
        cost += delta
        if hits >= minimum:
            candidates.append((hits, cost, k))
    if not candidates:
        raise ValueError('No feasible selection')

    def realize(k):
        selected = initial.copy()
        for _, index, x in changes[:k]:
            selected[index] = x
        return totals(selected, full)

    efficient = max(candidates, key=lambda x: (Fraction(x[0], x[1]), x[0]))
    cheapest = min(candidates, key=lambda x: (x[1], -x[0]))
    return dict(efficient=realize(efficient[2]), cheapest=realize(cheapest[2]))


def necessary_errors(rows, full, minimum, ref):
    """Exact count to beat a reference without the quality constraint, a lower bound with it."""
    def value(x):
        return x.hit * ref['generated'] - x.generated * ref['correct']

    choices, improvements = [], []
    for i, exits in enumerate(rows):
        base = max((x for x in exits if not x.wrong_exit), key=lambda x: (value(x), x.hit))
        best = max(exits, key=lambda x: (value(x), x.hit))
        choices.append(base)
        if value(best) > value(base):
            improvements.append((value(best) - value(base), i, best))
    surplus = sum(map(value, choices))
    for gain, index, alternative in sorted(improvements, reverse=True):
        if surplus > 0:
            break
        choices[index] = alternative
        surplus += gain
    if surplus <= 0:
        return dict(possible=False)
    witness = totals(choices, full)
    return dict(possible=True, minimum_wrong_early=witness['wrong_early'],
                meets_quality=witness['correct'] >= minimum, witness=witness)


def direct_caps(traces):
    """Cumulative charges for all direct caps, with maximum budget already applied in rollouts_v2."""
    all_lengths, correct_lengths = Counter(), Counter()
    for t in traces:
        answer = t['b']['0']
        length = answer['ft']
        if not 0 < length <= FULL:
            raise ValueError('Invalid direct generation length')
        all_lengths[length] += 1
        correct_lengths[length] += int(answer['ok'])
    outstanding = len(traces)
    hits = tokens = 0
    rows = []
    for cap in range(1, FULL + 1):
        tokens += outstanding
        outstanding -= all_lengths[cap]
        hits += correct_lengths[cap]
        rows.append(dict(cap=cap, correct=hits, accuracy=hits / len(traces), generated=tokens,
                         correct_per_1000=1000 * hits / tokens))
    return dict(direct=rows[-1], strongest_cap=max(rows, key=lambda r: Fraction(r['correct'], r['generated'])))


def analyze(traces):
    full = [options(t, ())[0] for t in traces]
    minimum = sum(x.hit for x in full) - len(full) // 50
    refs = direct_caps(traces)
    report = dict(paths=len(traces), minimum=minimum, full=totals(full, full), **refs, schedules={})
    schedules = [s for k in range(1, 4) for s in itertools.combinations(CHECKS, k)]
    for s, skip in [*((s, False) for s in schedules), (CHECKS, True)]:
        rows = [options(t, s, skip) for t in traces]
        name = 'skip_unused' if skip else '+'.join(map(str, s))
        result = {m: optimum(rows, full, minimum, m) for m in MODES}
        result['necessary_errors'] = {label: necessary_errors(rows, full, minimum, ref)
                                      for label, ref in refs.items()}
        report['schedules'][name] = result
    return report


def run(output):
    traces, hashes = inputs()
    report = analyze(traces)
    report['sources'] = dict(rollouts_v2=hashes, split=digest(SPLIT), code=digest(Path(__file__)),
                             design=digest(STUDY / 'design.md'))
    with output.open('x') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print('Reference', report['direct']['correct_per_1000'])
    for name, v in report['schedules'].items():
        print(name, *(round(v[m]['efficient']['correct_per_1000'], 4) for m in MODES),
              v['necessary_errors']['direct'].get('minimum_wrong_early'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
