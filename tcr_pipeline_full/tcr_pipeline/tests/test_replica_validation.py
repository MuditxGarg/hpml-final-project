from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
import validate_replica_capacity as study


def result(passed=24, timely=-.05, correct=0):
    conditions = [dict(arm=arm,intervals=24,passed=passed if arm=='replicas2' else 22,math=500,
                       timely_math=300,active_gpu_s=8000,worst_s=23,deliveries_per_gpu_hour=800)
                  for arm in ('mixed2048','replicas2')]
    quality = dict(candidate='replicas2',reference='mixed2048',timely=dict(ci95=[timely,.01]),
                   correct=dict(ci95=[correct,.03]))
    return dict(complete=True,groups=['capacity-e4-r1','capacity-e4-r2'],conditions=conditions,
                quality=[quality],allocated_gpu_hours=4)


@pytest.mark.parametrize('passed,timely,correct,advance', [
    (24,-.05,-.05,True), (23,.05,.10,False), (24,-.051,0,False), (24,0,-.051,False)])
def test_independently_verified_gate(tmp_path, monkeypatch, passed, timely, correct, advance):
    parent, published = tmp_path/'original', tmp_path/'published'
    verified = parent/'verified-results'
    verified.mkdir(parents=True)
    published.mkdir()
    spec = dict(root=str(tmp_path),parent=str(parent),parent_output=str(published))
    monkeypatch.setattr(study,'frozen',lambda config:(tmp_path,{}))
    monkeypatch.setattr(study,'missed_intervals',lambda path:[])
    submitted = []
    monkeypatch.setattr(study,'submit',lambda config,protocol,stage,windows:submitted.append((stage,windows)))
    study.write(verified/'decision.json',dict(full_followup=True,protocol_sha256=study.PARENT_PROTOCOL,
                measured_offer_count=7500,stages=[dict(next_stage='capacity'),result(passed,timely,correct)]))
    receipt = dict(status='verified',published_decision_sha256='wrong',measured_offers=7500)
    study.write(published/'independent-verification.json',receipt)
    with pytest.raises(ValueError,match='independent verification'):
        study.gate(spec)
    assert submitted == [] and not (tmp_path/'parent-result.json').exists()
    receipt['published_decision_sha256'] = study.sha(verified/'decision.json')
    study.write(published/'independent-verification.json',receipt)
    study.gate(spec)
    assert study.read(tmp_path/'parent-result.json')['passed'] == advance
    assert (tmp_path/'parent-results/independent-verification.json').exists()
    assert submitted == ([('capacity',study.WINDOWS)] if advance else [])


def test_gate_requires_complete_finite_quality_and_all_intervals():
    for r in (result(timely=float('nan')),result(correct=float('nan')),result(passed=25)):
        with pytest.raises(ValueError):
            study.decision(r,24)
    with pytest.raises(ValueError):
        study.decision(result(),48)


def test_gate_follows_replacement_verification_once(tmp_path, monkeypatch):
    parent = tmp_path/'original'
    parent.mkdir()
    config = dict(root=str(tmp_path),parent=str(parent),parent_output=str(tmp_path/'published'),cpu_python='python')
    monkeypatch.setattr(study,'frozen',lambda unused:(tmp_path,{}))
    study.write(parent/'jobs.json',{'audit-capacity':dict(job='111')})
    study.write(parent/'verification-jobs.json',{'111':dict(job='222')})
    study.write(tmp_path/'gate-jobs.json',{'110':dict(job='120')})
    monkeypatch.setattr(study.subprocess,'check_output',lambda *a,**kw:'222|PENDING|\n')
    submitted = []
    def batch(root, name, args):
        assert '--dependency=afterany:222' in args
        submitted.append(name)
        return dict(job='333')
    monkeypatch.setattr(study,'batch',batch)
    study.gate(config)
    assert study.schedule_gate(config,'222') == '333'
    assert submitted == ['holdout-gate'] and not (tmp_path/'parent-result.json').exists()
