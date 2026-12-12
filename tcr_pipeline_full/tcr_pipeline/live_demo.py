"""Live demo: background load on a real vLLM server, and questions answered by fixed actions or a frozen policy.

It reuses the harness code paths so a live answer is produced and judged exactly as in the matched runs:
  - background requests: reference-budget lengths with ignore_eos, as in the calibration and matched runs;
  - target answers: real_answer_validation.generate_sample and aggregate (thinking cut at the budget, majority vote);
  - correctness: answer_scoring.is_correct against the gold answer;
  - policy decisions: load_policy policies reading the newest /metrics sample, as policy_runner does.
Nothing is written to disk and nothing leaves the machine. Live answers are a demonstration, not a measurement.

    python live_demo.py --url http://127.0.0.1:8001 --model m --plan PLAN.json --gold GOLD.json --prompts PROMPTS.json \
        --lengths lengths_v2.json --calibration CALIBRATION.json --policies POLICIES.json --port 8765
then open http://127.0.0.1:8765 (the page is demo/live.html).
"""
import argparse
import hashlib
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from answer_scoring import is_correct
from load_policy import load_policies, parse_action, read_signal
from matched_serving import http
from profiling_pass import parse_metrics
from real_answer_validation import aggregate, generate_sample
from sustained_calibration import KV, RUNNING, WAITING

PREEMPT = 'vllm:num_preemptions_total'
FIXED = ('1:0', '4:0', '1:2048')
PAGE = Path(__file__).resolve().parents[2] / 'demo' / 'live.html'


class LiveDemo:
    def __init__(self, url, model, questions, gold, background_prompts, pool, reference_budget, policies, rates,
                 loose_target_s, tokenizer, seed=20261202, timeout_s=300, max_background=256):
        self.url, self.model, self.tokenizer = url.rstrip('/'), model, tokenizer
        self.questions = {q['id']: q for q in questions}
        self.order = [q['id'] for q in questions]
        self.gold, self.background_prompts, self.pool = gold, background_prompts, pool
        self.reference_budget, self.policies, self.rates = reference_budget, policies, rates
        self.loose, self.seed, self.timeout_s = loose_target_s, seed, timeout_s
        self.level, self.rate = 'idle', 0.0
        self.t0, self.samples, self.jobs, self.counter = time.monotonic(), [], [], 0
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.background = ThreadPoolExecutor(max_workers=max_background)
        self.workers = ThreadPoolExecutor(max_workers=32)
        self.rng = random.Random(seed)
        self.background_sent = self.background_late = 0

    # --- server telemetry and background load -------------------------------------------------------------------
    def now(self):
        return time.monotonic() - self.t0

    def sample_loop(self, interval=1.0):
        while not self.stop.is_set():
            try:
                metrics = parse_metrics(http(self.url + '/metrics', timeout=2))
                with self.lock:
                    self.samples.append(dict(at_s=self.now(), metrics=metrics))
                    del self.samples[:-900]
            except Exception:  # a missed sample only makes the next decision fall back to (1,0)
                pass
            self.stop.wait(interval)

    def set_level(self, level):
        if level != 'idle' and level not in self.rates:
            raise ValueError(f'unknown load level {level}')
        self.level, self.rate = level, (0.0 if level == 'idle' else self.rates[level])

    def background_request(self):
        prompt = self.background_prompts[self.rng.randrange(len(self.background_prompts))]
        body = dict(model=self.model, prompt=prompt['thinking' if self.reference_budget else 'nothinking'],
                    max_tokens=self.rng.choice(self.pool), ignore_eos=True, temperature=.6, top_p=.95, stream=False,
                    seed=self.rng.randrange(2 ** 31))
        start = time.monotonic()
        try:
            http(self.url + '/v1/completions', body, self.timeout_s)
            late = time.monotonic() - start > self.loose
        except Exception:
            late = True
        with self.lock:
            self.background_late += int(late)

    def load_loop(self):
        while not self.stop.is_set():
            rate = self.rate
            if rate <= 0:
                self.stop.wait(.2)
                continue
            self.stop.wait(self.rng.expovariate(rate))
            if self.rate > 0 and not self.stop.is_set():
                with self.lock:
                    self.background_sent += 1
                self.background.submit(self.background_request)

    def start(self):
        for loop in (self.sample_loop, self.load_loop):
            threading.Thread(target=loop, daemon=True).start()
        return self

    def close(self):
        self.stop.set()
        self.background.shutdown(wait=False, cancel_futures=True)
        self.workers.shutdown(wait=False, cancel_futures=True)

    # --- target questions ---------------------------------------------------------------------------------------
    def decide(self, strategy, question_id):
        if strategy in self.policies:
            with self.lock:
                signal = read_signal(list(self.samples), self.now())
            action, reason = self.policies[strategy].choose(signal, self.seed, question_id)
            return action, reason, signal
        return parse_action(strategy), 'fixed', None

    def answer(self, strategy, question_id, race=None):
        question = self.questions[question_id]
        (n, budget), reason, signal = self.decide(strategy, question_id)
        with self.lock:
            self.counter += 1
            job = dict(id=self.counter, race=race, strategy=strategy, question=question_id, level=self.level,
                       action=f'{n}:{budget}', reason=reason, kv=None if signal is None else round(signal['kv'], 3),
                       kv_mean=None if signal is None else round(signal['kv_mean'], 3),
                       asked_s=round(self.now(), 2), status='running')
            self.jobs.append(job)
        started = time.monotonic()

        def sample(k):
            seed = int(hashlib.sha256(f'{self.seed}:{question_id}:{job["id"]}:{k}'.encode()).hexdigest()[:8], 16) % (2 ** 31)
            send = lambda body, timeout: json.loads(http(self.url + '/v1/completions', dict(body, model=self.model), timeout))
            return generate_sample(question, budget, seed, self.tokenizer, send, max(0., self.timeout_s - (time.monotonic() - started)))
        with ThreadPoolExecutor(max_workers=n) as pool:
            parts = list(pool.map(sample, range(n)))
        result = aggregate(parts)
        latency = time.monotonic() - started
        correct = result['pred'] is not None and is_correct(self.gold[question_id], result['pred'])
        with self.lock:
            job.update(status=result['status'], pred=result['pred'], gold=self.gold[question_id], correct=bool(correct),
                       latency_s=round(latency, 2), on_time=result['status'] in ('completed', 'no_answer') and latency <= self.loose,
                       tokens=sum(p['completion_tokens'] for p in parts))
        return job

    def ask(self, strategy, question_id=None):
        question_id = question_id or self.rng.choice(self.order)
        return self.workers.submit(self.answer, strategy, question_id)

    def race(self, strategies, question_id=None):
        """The same question answered by every strategy at once, under the current load."""
        question_id = question_id or self.rng.choice(self.order)
        with self.lock:
            tag = self.counter + 1
        return [self.workers.submit(self.answer, s, question_id, tag) for s in strategies]

    def state(self):
        with self.lock:
            samples, jobs = list(self.samples), [dict(j) for j in self.jobs[-60:]]
            sent, late = self.background_sent, self.background_late
        first = next((s['metrics'].get(PREEMPT) for s in samples if PREEMPT in s['metrics']), 0) or 0
        kv_of = lambda m: next((m[key] for key in KV if key in m), 0.)   # the KV gauge was renamed across vLLM versions
        series = [[round(s['at_s'], 1), round(kv_of(s['metrics']), 4), int(s['metrics'].get(RUNNING, 0)),
                   int(s['metrics'].get(WAITING, 0)), int((s['metrics'].get(PREEMPT) or 0) - first)] for s in samples[-300:]]
        signal = read_signal(samples, self.now())
        return dict(level=self.level, rate_rps=self.rate, rates=self.rates, loose_target_s=self.loose, now_s=round(self.now(), 1),
                    kv_mean=None if signal is None else round(signal['kv_mean'], 4), series=series, jobs=jobs, background_sent=sent, background_late=late,
                    strategies=list(FIXED) + list(self.policies))


def handler_for(demo, page=PAGE):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, kind='application/json'):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ('/', '/live.html'):
                return self.reply(200, page.read_bytes(), 'text/html; charset=utf-8')
            if self.path == '/state':
                return self.reply(200, demo.state())
            if self.path == '/questions':
                return self.reply(200, [dict(id=q, level=demo.questions[q].get('level')) for q in demo.order])
            self.reply(404, dict(error='not found'))

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0)) or 0) or b'{}')
                if self.path == '/load':
                    demo.set_level(body['level'])
                    return self.reply(200, dict(level=demo.level, rate_rps=demo.rate))
                if self.path == '/ask':
                    if body['strategy'] not in FIXED and body['strategy'] not in demo.policies:
                        raise ValueError('unknown strategy')
                    demo.ask(body['strategy'], body.get('question'))
                    return self.reply(202, dict(queued=True))
                if self.path == '/race':
                    demo.race(body.get('strategies') or list(FIXED) + list(demo.policies), body.get('question'))
                    return self.reply(202, dict(queued=True))
            except (KeyError, ValueError) as exc:
                return self.reply(400, dict(error=str(exc)))
            self.reply(404, dict(error='not found'))
    return Handler


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('plan', 'gold', 'prompts', 'lengths', 'calibration', 'policies'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--url', default='http://127.0.0.1:8001')
    p.add_argument('--model', default='m')
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--policy-names', nargs='*', default=['kv-ladder', 'kv-switch'], help='policies from --policies offered on the page')
    args = p.parse_args(argv)
    calibration = json.loads(Path(args.calibration).read_text())
    budget = int(calibration['reference_budget'])
    specs, policies = load_policies(args.policies)
    from matched_real_answers import load_tokenizer
    questions = json.loads(Path(args.plan).read_text())['questions']
    chosen = {q['id'] for q in questions}   # as in the matched runs, background prompts exclude the target questions
    background = [q for q in json.loads(Path(args.prompts).read_text()) if q['id'] not in chosen]
    demo = LiveDemo(args.url, args.model, questions, json.loads(Path(args.gold).read_text()),
                    background, json.loads(Path(args.lengths).read_text())[str(budget)], budget,
                    {p.name: p for p in policies if p.name in args.policy_names},
                    dict(light=calibration['light_rate_rps'], contended=calibration['contended_rate_rps']),
                    max(calibration['latency_targets_s']), load_tokenizer()).start()
    server = ThreadingHTTPServer((args.host, args.port), handler_for(demo))
    print(f'live demo on http://{args.host}:{args.port}  (vLLM {args.url})', flush=True)
    try:
        server.serve_forever()
    finally:
        demo.close()


if __name__ == '__main__':
    main()
