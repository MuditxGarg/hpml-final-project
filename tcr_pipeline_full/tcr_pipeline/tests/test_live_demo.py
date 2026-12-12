import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import live_demo as ld
import load_policy as lp
from test_matched_real_answers import questions
from test_real_answer_validation import Tokenizer
from test_sustained_calibration import fake_server  # noqa: F401  (pytest fixture)

LADDER = dict(kind='threshold', name='kv-ladder', fallback='1:0', rules=[dict(action='1:2048', kv_below=.5), dict(action='4:0', kv_below=.8)])


def make_demo(url):
    qs = questions(3)
    return ld.LiveDemo(url, 'm', qs, {q['id']: '1' for q in qs}, [dict(thinking='bg', nothinking='bg')], [50, 80], 1024,
                       {'kv-ladder': lp.Threshold(LADDER)}, dict(light=2.0, contended=6.0), 30.0, Tokenizer(), timeout_s=30).start()


def wait(predicate, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return True
        time.sleep(.05)
    return False


def test_race_answers_one_question_with_every_strategy_under_load(fake_server):  # noqa: F811
    demo = make_demo(fake_server)
    try:
        demo.set_level('contended')
        assert wait(lambda: demo.background_sent >= 3 and len(demo.samples) >= 2)
        results = [f.result(timeout=30) for f in demo.race(['1:0', '4:0', '1:2048', 'kv-ladder'], 'q1')]
        assert [r['strategy'] for r in results] == ['1:0', '4:0', '1:2048', 'kv-ladder']
        assert all(r['status'] == 'completed' and r['correct'] and r['question'] == 'q1' for r in results)
        assert results[1]['action'] == '4:0' and results[2]['action'] == '1:2048'
        policy = results[3]
        assert policy['reason'] in ('rule 0', 'rule 1', 'fallback', 'no fresh signal') and policy['level'] == 'contended'
        state = demo.state()
        assert state['series'] and len(state['jobs']) == 4 and state['strategies'] == ['1:0', '4:0', '1:2048', 'kv-ladder']
        with demo.lock:   # the KV gauge is read under either of its vLLM names
            demo.samples.append(dict(at_s=demo.now(), metrics={'vllm:kv_cache_usage_perc': .42, 'vllm:num_requests_running': 3}))
        assert demo.state()['series'][-1][1:3] == [.42, 3]
        assert demo.state()['kv_mean'] is not None and 0 <= demo.state()['kv_mean'] <= 1
        switch = lp.Threshold(dict(kind='threshold', name='kv-switch', fallback='1:0', rules=[dict(action='1:2048', kv_mean_below=2.)]))
        demo.policies['kv-switch'] = switch
        job = demo.race(['kv-switch'], 'q2')[0].result(timeout=30)
        assert job['action'] == '1:2048' and job['reason'] == 'rule 0' and job['kv_mean'] is not None
    finally:
        demo.close()


def test_load_levels_and_idle():
    demo = ld.LiveDemo('http://127.0.0.1:9', 'm', questions(1), {}, [dict(thinking='b', nothinking='b')], [5], 0, {},
                       dict(light=1.0, contended=3.0), 10.0, Tokenizer())
    demo.set_level('light')
    assert demo.rate == 1.0
    demo.set_level('idle')
    assert demo.rate == 0.0
    try:
        demo.set_level('extreme')
        raise AssertionError('accepted an unknown level')
    except ValueError:
        pass


def test_http_routes(fake_server, tmp_path):  # noqa: F811
    demo = make_demo(fake_server)
    page = tmp_path / 'live.html'
    page.write_text('<html>live</html>')
    server = ThreadingHTTPServer(('127.0.0.1', 0), ld.handler_for(demo, page))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        assert urllib.request.urlopen(base + '/', timeout=5).read() == b'<html>live</html>'
        assert post('/load', dict(level='light'))[0] == 200 and demo.level == 'light'
        assert post('/load', dict(level='nope'))[0] == 400
        assert post('/ask', dict(strategy='9:9'))[0] == 400
        assert post('/ask', dict(strategy='kv-ladder', question='q0'))[0] == 202
        assert wait(lambda: any(j.get('status') == 'completed' for j in demo.state()['jobs']))
        state = json.loads(urllib.request.urlopen(base + '/state', timeout=5).read())
        assert state['level'] == 'light' and state['jobs'][0]['strategy'] == 'kv-ladder'
        assert len(json.loads(urllib.request.urlopen(base + '/questions', timeout=5).read())) == 3
    finally:
        server.shutdown()
        demo.close()
