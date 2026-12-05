"""Per-job action policies for the matched real-answer run.

A policy picks the action (N, B) of one target job at the moment the job arrives.

  threshold  load-adaptive: the first rule whose load conditions all hold gives the action;
             otherwise the fallback. Conditions read the newest server sample of the cell. A rule may
             also require `score_at_least`: the question's frozen score (the policy's `scores` map, for
             example an out-of-fold probe estimate of the gain from thinking) is at least the limit.
             A question without a score never meets that condition. `kv_mean_below` reads the mean KV
             usage of the samples of the last KV_MEAN_WINDOW_S seconds, which is steadier than one sample.
  mixture    load-blind baseline: a fixed share of jobs per action, assigned by a hash of the
             block seed and the question, so the assignment is the same at every background rate.

Policies are plain JSON, frozen before a run and copied into its manifest. Nothing here is
fitted; thresholds must come from earlier runs on other seeds. See docs/load-adaptive-controller.md.
"""
import bisect
import hashlib
import json
from pathlib import Path
import threading

from sustained_calibration import KV, RUNNING, WAITING

# Bins of the waiting-requests signal for freezing a queue-length policy: [0,1), [1,2), [2,4), ... doubling up to 4096.
WAITING_EDGES = (0, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)

# Trailing window of the smoothed KV signal, seconds, ending at the newest successful sample.
KV_MEAN_WINDOW_S = 60.

CONDITIONS = dict(kv_below=('kv', lambda value, limit: value < limit),
                  kv_mean_below=('kv_mean', lambda value, limit: value < limit),
                  waiting_at_most=('waiting', lambda value, limit: value <= limit),
                  running_below=('running', lambda value, limit: value < limit))


def parse_action(text):
    """Parse N:B and optional direct-generation limits +final@LIMIT or +cap@LIMIT."""
    base, separator, variant = str(text).partition('+')
    n, budget = (int(part) for part in base.split(':'))
    if n < 1 or budget < 0:
        raise ValueError(f'bad action {text!r}')
    if separator:
        kind, marker, limit = variant.partition('@')
        if not marker or kind not in ('cap', 'final'):
            raise ValueError(f'bad generation limit {text!r}')
        cap = int(limit)
        if budget != 0 or not 0 < cap < 2048:
            raise ValueError(f'bad capped action {text!r}')
        return (n, budget, cap, 'cap') if kind == 'cap' else (n, budget, cap)
    return n, budget


def kv_of(metrics):
    """KV usage of one sample, or None: the gauge was renamed across vLLM versions."""
    kv = [metrics[key] for key in KV if key in metrics] if metrics else []
    return kv[0] if kv else None


def read_signal(samples, now_s):
    """Newest successful server sample as the load signal, with its age, and the mean KV usage of the
    successful samples of the KV_MEAN_WINDOW_S seconds up to it. None when there is no sample yet."""
    for index in range(len(samples) - 1, -1, -1):
        sample = samples[index]
        metrics = sample.get('metrics')
        kv = kv_of(metrics)
        if kv is None:
            continue
        window = []
        for earlier in reversed(samples[:index + 1]):
            if earlier['at_s'] < sample['at_s'] - KV_MEAN_WINDOW_S:
                break
            value = kv_of(earlier.get('metrics'))
            if value is not None:
                window.append(value)
        return dict(kv=kv, waiting=metrics.get(WAITING, 0.), running=metrics.get(RUNNING, 0.),
                    age_s=now_s - sample['at_s'], kv_mean=sum(window) / len(window))
    return None


class Threshold:
    kind = 'threshold'

    def __init__(self, spec):
        self.name, self.fallback = spec['name'], parse_action(spec['fallback'])
        self.max_age_s = float(spec.get('max_signal_age_s', 5))
        self.scores = {str(q): float(v) for q, v in spec.get('scores', {}).items()}
        self.rules = []
        for rule in spec['rules']:
            unknown = set(rule) - set(CONDITIONS) - {'action', 'score_at_least'}
            if unknown or len(rule) < 2:
                raise ValueError(f'rule needs an action and known conditions, got {sorted(rule)}')
            if 'score_at_least' in rule and not self.scores:
                raise ValueError('a rule with score_at_least needs the policy scores map')
            self.rules.append((parse_action(rule['action']), {k: float(v) for k, v in rule.items() if k != 'action'}))

    def choose(self, signal, seed, question_id):
        # Without a fresh signal the policy cannot show that an expensive action is affordable.
        if signal is None or signal['age_s'] > self.max_age_s:
            return self.fallback, 'no fresh signal'
        score = self.scores.get(str(question_id))
        for index, (action, limits) in enumerate(self.rules):
            if all(score is not None and score >= limit if key == 'score_at_least'
                   else CONDITIONS[key][1](signal[CONDITIONS[key][0]], limit) for key, limit in limits.items()):
                return action, f'rule {index}'
        return self.fallback, 'fallback'


class Mixture:
    kind = 'mixture'

    def __init__(self, spec):
        self.name = spec['name']
        self.shares = [(parse_action(action), float(share)) for action, share in spec['shares'].items()]
        if not self.shares or min(s for _, s in self.shares) < 0 or abs(sum(s for _, s in self.shares) - 1) > 1e-9:
            raise ValueError('mixture shares must be non-negative and sum to 1')

    def choose(self, signal, seed, question_id):
        draw = int(hashlib.sha256(f'{self.name}:{seed}:{question_id}'.encode()).hexdigest()[:12], 16) / 16 ** 12
        total = 0.
        for action, share in self.shares:
            total += share
            if draw < total:
                return action, 'mixture'
        return self.shares[-1][0], 'mixture'


class Quota:
    """Compare live queue feedback and a load-blind choice with identical action counts."""
    kind = 'quota'

    def __init__(self, spec):
        self.name = spec['name']
        self.mode = spec['mode']
        self.count = spec['limited_count']
        self.standard = parse_action(spec['standard'])
        self.limited = parse_action(spec['limited'])
        self.max_age_s = float(spec.get('max_signal_age_s', 5))
        if self.mode not in ('queue', 'blind') or type(self.count) is not int or self.count < 0:
            raise ValueError('Quota requires a nonnegative integer count and queue or blind mode')
        if self.standard == self.limited or self.max_age_s < 0:
            raise ValueError('Quota requires two distinct actions and a nonnegative signal age')

    def for_cell(self, targets, seed):
        return QuotaCell(self, targets, seed)


class QuotaCell:
    def __init__(self, policy, targets, seed):
        self.policy = policy
        self.name = policy.name
        self.seed = seed
        self.targets = set(targets)
        if len(self.targets) != len(targets) or policy.count > len(targets):
            raise ValueError('Quota count exceeds the cohort or target IDs repeat in the cell')
        ranking = sorted(targets, key=lambda q: hashlib.sha256(f'{self.name}:{seed}:{q}'.encode()).digest())
        self.blind = set(ranking[:policy.count])
        self.assigned = {}
        self.limited_used = 0
        self.lock = threading.Lock()

    def choose(self, signal, seed, question_id):
        if seed != self.seed or question_id not in self.targets:
            raise ValueError('Quota decision outside its bound cell')
        with self.lock:
            if question_id not in self.assigned:
                p = self.policy
                if p.mode == 'blind':
                    limited, reason = question_id in self.blind, 'seeded assignment'
                else:
                    stale = signal is None or signal['age_s'] > p.max_age_s
                    limited = stale or signal['waiting'] > 0
                    reason = 'no fresh signal' if stale else ('queue occupied' if limited else 'queue empty')
                    remaining = len(self.targets) - len(self.assigned)
                    needed = p.count - self.limited_used
                    if limited and needed == 0:
                        limited, reason = False, 'quota override to standard'
                    elif not limited and needed == remaining:
                        limited, reason = True, 'quota override to limited'
                self.limited_used += int(limited)
                self.assigned[question_id] = (p.limited if limited else p.standard, reason, len(self.assigned))
            return self.assigned[question_id][:2]

    def decision_index(self, question_id):
        with self.lock:
            return self.assigned[question_id][2]


def load_policies(path):
    specs = json.loads(Path(path).read_text())
    policies = [dict(threshold=Threshold, mixture=Mixture, quota=Quota)[spec['kind']](spec) for spec in specs]
    names = [p.name for p in policies]
    if len(set(names)) != len(names) or any(not name or not name.replace('-', '').isalnum() for name in names):
        raise ValueError('policy names must be distinct and use only letters, digits and hyphens')
    return specs, policies


def signal_bin(signal, value, width):
    """(from, to) of the bin holding a signal value: KV usage in bins of `width`, waiting requests in WAITING_EDGES."""
    if signal == 'kv':
        index = min(int(value / width), int(round(1 / width)) - 1)
        return round(index * width, 6), round((index + 1) * width, 6)
    index = min(max(bisect.bisect_right(WAITING_EDGES, value) - 1, 0), len(WAITING_EDGES) - 2)
    return WAITING_EDGES[index], WAITING_EDGES[index + 1]


def arrival_table(runs, width=.1, signal_name='kv'):
    """On-time rate of target jobs of each fixed action, by the load signal at the job's arrival.

    `signal_name` is 'kv' (KV-cache usage, bins of `width`) or 'waiting' (waiting requests, bins of WAITING_EDGES).
    `runs` are matched real-answer run directories. On time means completed within the loose
    latency target of that run, whether or not the answer was right; failures count as late.
    """
    bins = {}
    for run in map(Path, runs):
        manifest = json.loads((run / 'manifest.json').read_text())
        loose = max(manifest['latency_targets_s'])
        for block in manifest['completed']:
            for cell in json.loads((run / block / 'cells.json').read_text()):
                if cell['control'] or cell.get('policy'):
                    continue
                samples = [json.loads(line) for line in (run / block / f'{cell["cell"]}-server.jsonl').read_text().splitlines()]
                for line in (run / block / f'{cell["cell"]}.jsonl').read_text().splitlines():
                    row = json.loads(line)
                    if row['stream'] != 'target' or not row.get('measured'):
                        continue
                    reading = read_signal([s for s in samples if s['at_s'] <= row['at_s']], row['at_s'])
                    if reading is None:
                        continue
                    key = (f'{cell["n"]}:{cell["budget"]}', signal_bin(signal_name, reading[signal_name], width))
                    entry = bins.setdefault(key, dict(jobs=0, on_time=0))
                    entry['jobs'] += 1
                    entry['on_time'] += int(row['status'] in ('completed', 'no_answer') and row['latency_s'] <= loose)
    return [{'action': action, f'{signal_name}_from': low, f'{signal_name}_to': high, **entry, 'on_time_rate': entry['on_time'] / entry['jobs']}
            for (action, (low, high)), entry in sorted(bins.items())]


def freeze_threshold(table, action, min_on_time, min_jobs, signal='kv'):
    """Upper signal limit (exclusive) for an action: the start of the first bin that is too late or too thin to judge.

    Bins below the lowest well-populated one are taken as affordable: a lighter server is assumed not to be slower.
    0 means the action is never allowed.
    """
    low, high = f'{signal}_from', f'{signal}_to'
    rows = sorted((r for r in table if r['action'] == action), key=lambda r: r[low])
    while rows and rows[0]['jobs'] < min_jobs:
        rows.pop(0)
    limit = rows[0][low] if rows else 0.
    for row in rows:
        if row[low] > limit + 1e-9 or row['jobs'] < min_jobs or row['on_time_rate'] < min_on_time:
            break
        limit = row[high]
    return limit if rows and limit > rows[0][low] else 0.


def freeze(argv=None):
    import argparse
    import hashlib as h
    p = argparse.ArgumentParser(description='Freeze a threshold policy from earlier matched runs (other seeds than the run it will be used in).')
    p.add_argument('--runs', nargs='+', required=True, help='matched real-answer run directories')
    p.add_argument('--prefer', nargs='+', required=True, help='actions in order of preference, for example 1:2048 4:0')
    p.add_argument('--fallback', default='1:0')
    p.add_argument('--name', default='kv-ladder')
    p.add_argument('--min-on-time', type=float, default=.9)
    p.add_argument('--min-jobs', type=int, default=20)
    p.add_argument('--bin-width', type=float, default=.1, help='KV-usage bin width; the waiting signal uses fixed doubling bins')
    p.add_argument('--signal', choices=('kv', 'waiting'), default='kv',
                   help='kv: allow an action below a KV-usage limit; waiting: allow it while at most k requests wait')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    table = arrival_table(args.runs, args.bin_width, args.signal)
    limits = [(a, freeze_threshold(table, a, args.min_on_time, args.min_jobs, args.signal)) for a in args.prefer]
    if args.signal == 'kv':
        rules = [dict(action=a, kv_below=limit) for a, limit in limits]
        kept = [r for r in rules if r['kv_below'] > 0]
    else:  # waiting counts are whole numbers: below an exclusive limit of k means at most k - 1 waiting
        rules = [dict(action=a, waiting_at_most=limit - 1) for a, limit in limits]
        kept = [r for r in rules if r['waiting_at_most'] >= 0]
    policy = dict(kind='threshold', name=args.name, fallback=args.fallback, rules=kept)
    Threshold(policy)  # reject a malformed result before writing anything
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'policies.json').write_text(json.dumps([policy], indent=2) + '\n')
    (out / 'freeze.json').write_text(json.dumps(dict(
        rule=f'an action is allowed below the start of the first {args.signal} bin whose on-time rate is under min_on_time or that holds fewer than min_jobs jobs; bins below the lowest well-populated bin count as affordable',
        arguments=vars(args), thresholds=rules, table=table,
        sources={str(Path(r).resolve()): h.sha256((Path(r) / 'manifest.json').read_bytes()).hexdigest() for r in args.runs},
        seeds_used=sorted({json.loads((Path(r) / b / 'cells.json').read_text())[0]['seed'] for r in args.runs
                           for b in json.loads((Path(r) / 'manifest.json').read_text())['completed']}),
        caveat='thresholds describe these runs on this machine; evaluate the policy on other seeds only'), indent=2) + '\n')
    print(out / 'policies.json')
