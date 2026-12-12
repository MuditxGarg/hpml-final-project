import json

import pytest

import freeze_kv_switch as fs
import load_policy as lp


def calibration(light_kv=.2, contended_kv=.6, status='complete'):
    rung = lambda rate, kv: dict(rate_rps=rate, queue=dict(kv_cache_mean=kv))
    return dict(status=status, light_rate_rps=1.5, contended_rate_rps=3.0,
                rungs=[rung(.5, .05), rung(1.5, light_kv), rung(3.0, contended_kv), rung(3.5, .9)])


def test_limit_is_the_midpoint_of_the_light_and_contended_rungs():
    assert fs.switch_limit(calibration()) == (.4, .2, .6)
    with pytest.raises(ValueError):
        fs.switch_limit(calibration(status='unstable'))
    with pytest.raises(ValueError):
        fs.switch_limit(calibration(light_kv=.7))


def test_freeze_appends_kv_switch_to_the_base_policies(tmp_path):
    cal, base = tmp_path / 'cal.json', tmp_path / 'base.json'
    cal.write_text(json.dumps(calibration()))
    base_policies = [dict(kind='threshold', name='kv-ladder', fallback='1:0', rules=[dict(action='4:0', kv_below=.8)])]
    base.write_text(json.dumps(base_policies))
    fs.main(['--calibration', str(cal), '--base-policies', str(base), '--output', str(tmp_path / 'out')])
    policies = json.loads((tmp_path / 'out' / 'policies.json').read_text())
    assert policies[:-1] == base_policies
    assert policies[-1] == dict(kind='threshold', name='kv-switch', fallback='1:0', rules=[dict(action='1:2048', kv_mean_below=.4)])
    switch = lp.load_policies(tmp_path / 'out' / 'policies.json')[1][-1]
    assert switch.choose(dict(kv=.9, waiting=0, running=1, age_s=.1, kv_mean=.39), 1, 'q') == ((1, 2048), 'rule 0')
    assert switch.choose(dict(kv=.1, waiting=0, running=1, age_s=.1, kv_mean=.41), 1, 'q') == ((1, 0), 'fallback')
    assert json.loads((tmp_path / 'out' / 'freeze.json').read_text())['limit'] == .4
    with pytest.raises(FileExistsError):
        fs.main(['--calibration', str(cal), '--base-policies', str(base), '--output', str(tmp_path / 'out')])
