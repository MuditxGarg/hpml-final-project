import json
import math

import pytest

import kv_fluid_model as f


def rung(index, running, kv, tps, stable=True):
    return dict(rung=index, stable=stable, queue=dict(running_mean=running, kv_cache_mean=kv, tokens_per_s=tps))


def test_fit_recovers_a_line_and_skips_unstable_rungs(tmp_path):
    # tau = 0.01 + 1e-6 * K, with K = kv * 1000 tokens; tokens/s = running / tau.
    rungs = [rung(i, r, k, r / (.01 + 1e-6 * k * 1000)) for i, (r, k) in enumerate([(5, .1), (10, .3), (20, .6)])]
    rungs.append(rung(3, 50, .99, 1., stable=False))
    (tmp_path / 'cal').mkdir()
    (tmp_path / 'cal' / 'calibration.json').write_text(json.dumps(dict(rungs=rungs)))
    points = f.calibration_points([tmp_path / 'cal'], 1000)
    assert [p['rung'] for p in points] == [0, 1, 2]
    model = f.fit(points, 'kv')
    assert model['a'] == pytest.approx(.01) and model['k'] == pytest.approx(1e-6) and model['rms_s'] < 1e-12
    with pytest.raises(ValueError):
        f.fit(points[:1], 'kv')


def test_prediction_solves_the_fixed_point_and_reports_overload():
    model = dict(form='kv', a=.01, k=1e-6)
    p = f.predict_demand(G=1000., W=500_000., model=model, capacity=10_000.)
    assert p['tau_s'] == pytest.approx(.01 / (1 - .5)) and p['kv_usage'] == pytest.approx(500_000 * .02 / 10_000)
    # Self-consistent: K = W * tau, and tau = a + k * K.
    assert p['tau_s'] == pytest.approx(.01 + 1e-6 * 500_000 * p['tau_s'])
    assert f.predict_demand(1000., 1_000_000., model, 10_000.) == dict(tau_s=None, kv_usage=None, sustainable=False)
    seq = f.predict_demand(1000., 500_000., dict(form='seq', a=.01, k=1e-4), 10_000.)
    assert seq['tau_s'] == pytest.approx(.01 / (1 - .1))


def test_depth_loads_the_cache_more_than_width_for_the_same_tokens():
    one_long = f.cell_demand([target([(100, 2000)])], 100, 100.)
    four_short = f.cell_demand([target([(100, 500)] * 4)], 400, 100.)
    assert one_long['G'] == four_short['G'] == 20.
    assert one_long['W'] > 3 * four_short['W']


def target(stages_per_sample):
    usage = lambda p, l: dict(response=dict(usage=dict(prompt_tokens=p, completion_tokens=l)))
    return dict(stream='target', parts=[dict(stages=[usage(p, l)]) for p, l in stages_per_sample])


def test_cell_demand_splits_background_prompts_from_the_server_count():
    rows = [target([(50, 10), (50, 10)]), dict(stream='background', completion_tokens=100), dict(stream='background', completion_tokens=100),
            dict(stream='background', status='drop')]
    demand = f.cell_demand(rows, prompt_tokens_total=100 + 2 * 30, duration_s=10.)
    assert demand['background_prompt_tokens'] == 30 and demand['sequences'] == 4
    assert demand['G'] == pytest.approx((10 + 10 + 100 + 100) / 10)
    assert demand['W'] == pytest.approx((2 * (50 * 10 + 50) + 2 * (30 * 100 + 5000)) / 10)


def test_auc_counts_ties_half_and_needs_both_classes():
    assert f.auc([.1, .5, math.inf], [False, True, True]) == 1.
    assert f.auc([.5, .5], [True, False]) == .5
    assert f.auc([.1], [True]) is None


def test_end_to_end_on_a_small_run(tmp_path):
    (tmp_path / 'cal').mkdir()
    (tmp_path / 'cal' / 'calibration.json').write_text(json.dumps(dict(rungs=[
        rung(i, r, k, r / (.01 + 1e-6 * k * 1000)) for i, (r, k) in enumerate([(5, .1), (10, .3), (20, .6)])])))
    run = tmp_path / 'run'
    (run / 'seed-1-light').mkdir(parents=True)
    (run / 'manifest.json').write_text(json.dumps(dict(completed=['seed-1-light'], window_s=90., configuration=dict(warmup=10.))))
    cells = []
    for name, stages, pre in (('cell-0-N1-B0', [(100, 100)], 0), ('cell-1-N1-B2048', [(100, 2000)], 3)):
        cells.append(dict(cell=name, seed=1, rate_label='light', n=1, budget=0 if pre == 0 else 2048, control=False,
                          server=dict(counters=dict(prompt_tokens=100, preemptions=pre), kv_cache=dict(mean=.2, max=.5), waiting=dict(max=0)),
                          streams=dict(background=dict(latency_s=dict(p95=5. if pre == 0 else 50.)))))
        (run / 'seed-1-light' / f'{name}.jsonl').write_text(json.dumps(target(stages)) + '\n')
    (run / 'seed-1-light' / 'cells.json').write_text(json.dumps(cells))
    f.main(['--calibration', str(tmp_path / 'cal'), '--matched', str(run), '--capacity-tokens', '1000', '--late-s', '40',
            '--output', str(tmp_path / 'out')])
    summary = json.loads((tmp_path / 'out' / 'summary.json').read_text())
    kv = [r for r in summary['results'] if r['model']['form'] == 'kv'][0]
    assert kv['cells'] == 2 and kv['auc_preempted'] == 1. and kv['auc_late_background'] == 1.
    assert len((tmp_path / 'out' / 'cells.jsonl').read_text().splitlines()) == 4
    with pytest.raises(FileExistsError):
        f.main(['--calibration', str(tmp_path / 'cal'), '--matched', str(run), '--capacity-tokens', '1000', '--late-s', '40',
                '--output', str(tmp_path / 'out')])
