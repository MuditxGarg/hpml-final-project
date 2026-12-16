import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
import a100_switching_study as study
import analyze_archived_a100_switching as archived
import matched_real_answers as matched


def test_historical_switch_results_reconstruct_from_public_tables_and_cells():
    archive = study.RESULTS/'2026-12-02-a100-switching-load'
    result = archived.analyze(archive/'evidence.zip')
    assert archived.encode(result) == (archive/'analysis.json').read_bytes()
    switch, direct = (result['totals'][a] for a in ('kv-switch','(1,0)'))
    assert (switch['target_correct_loose'],direct['target_correct_loose'],switch['target_jobs']) == (535,533,750)
    gap = result['switch_minus_fixed']['(1,0)']
    assert gap['switch_minus_fixed'] == pytest.approx(2/750)
    assert gap['ci95'][0] < 0 < gap['ci95'][1]
    assert len(result['unfinished_tracker_uploads']) == 1


def test_trailing_kv_crossing_uses_pre_transition_samples():
    samples = [(s,float(s>=80)) for s in range(160)]
    assert archived.first_crossings(samples,80,.5) == {'instantaneous':0,'mean_60s':30}
    assert archived.first_crossings(samples[:95],80,.5)['mean_60s'] is None


def test_registered_inputs_through_serving_cli(tmp_path, monkeypatch):
    with ZipFile(study.HERE/'inputs.zip') as archive:
        archive.extractall(tmp_path)
    inputs = tmp_path/'a100-switching'
    registration = study.registration_for(inputs)
    hw = tmp_path/'hardware.json'
    hardware = study.read(study.CAL)['hardware_user_supplied']
    study.write(hw, hardware)
    monkeypatch.setattr(matched, 'environment', lambda url: {})
    monkeypatch.setattr(matched, 'execute', lambda *args: None)
    background = {q['id'] for q in study.read(inputs/'background.json')}
    seen = set()
    for seed in study.SEEDS:
        run = tmp_path/f'a100-switch-{seed}-matched'
        args = (inputs/f'matched-{seed}.args').read_text().replace(study.CLOUD, str(inputs)).splitlines()
        matched.main(['run', *args, '--hardware-json', str(hw), '--out', str(run)])
        manifest = study.read(run/'manifest.json')
        assert manifest['configuration']['deadline_scope'] == 'block'
        assert manifest['background_prompts'] == len(background) == 350
        questions = set(study.read(inputs/f'gold-{seed}.json'))
        assert len(questions) == 220 and questions.isdisjoint(seen | background)
        seen.update(questions)
        cells, rows = [], []
        for schedule in study.SCHEDULES:
            block = f'seed-{seed}-{schedule}'
            offers = study.validate_block(run, block, registration['blocks'][block], questions)
            order = study.read(run/block/'order.json')
            assert len(order) == 5 and order.count([0,0]) == 1
            # Place synthetic scorer output behind the real preflight manifest to exercise the decision audit.
            for arm in order:
                policy = arm if isinstance(arm,str) else None
                n, budget = (None,None) if policy else arm
                cells.append(dict(seed=seed,rate=schedule,policy=policy,n=n,budget=budget))
                if n != 0:
                    rows.extend(dict(seed=seed,rate=schedule,question=q,policy=policy,n=n,budget=budget,
                                     phase_rate=offer['phase_rate'],correct_loose=int(bool(policy)))
                                for q,offer in offers.items())
        manifest.update(status='complete',completed=manifest['blocks'])
        study.write(run/'manifest.json', manifest)
        study.write(run/'summary.json', dict(cells=cells,power_check={}))
        (run/'scored.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))

    scores, _, switches, _ = study.collect(inputs, tmp_path)
    assert len(seen) == 660 and len(scores) == 5280 and len(switches) == 6
    monkeypatch.setattr(study, 'DRAWS', 211)
    gaps = study.contrasts(scores)
    assert all(g['ci95'] == [1,1] for group in gaps.values() for g in group.values())
    # A tie against one fixed alternative blocks the superiority claim.
    for key in scores:
        if key[-1] == study.FIXED[0]:
            scores[key] = 1
    assert study.contrasts(scores)['square']['1:0']['ci95'] == [0,0]
    (run/'scored.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows[:-1]))
    with pytest.raises(ValueError, match='Missing targets'):
        study.collect(inputs, tmp_path)
    study.write(run/'scored.jsonl', {})
    manifest['hardware_user_supplied']['gpu_model'] = 'another GPU'
    study.write(run/'manifest.json', manifest)
    with pytest.raises(ValueError, match='mismatched A100'):
        study.collect(inputs, tmp_path)


def test_transition_diagnostics_and_exact_blind_quota(tmp_path):
    rows = [dict(question=str(i),rate='square',at_s=t,chosen=a,status=status,
                 latency_s=latency,correct=correct,correct_loose=timely)
            for i,(t,a,status,latency,correct,timely) in enumerate([
                (150,'1:2048','completed',8,1,1), (340,'1:2048','completed',25,1,0),
                (362,None,'drop',None,0,0), (372,'1:0','completed',9,1,1), (450,'1:0','completed',6,0,0)])]
    diagnostic = study.transition_summary(rows, 19.1456)
    assert diagnostic['first_offer_with_expected_action_s_after_transition'] == 12
    assert diagnostic['periods']['last_60s_before']['eventual_correct_but_late'] == 1
    assert diagnostic['periods']['first_60s_after']['transport_failure'] == 1
    study.write(tmp_path/'registration.json',dict(target_fraction=.05, blocks={'seed-7-square':dict(trace='trace')}))
    dest = tmp_path/'blind'
    def plan():
        return study.blind_replay(tmp_path, dest, {(7,'square'):rows})['seed-7-square']
    assert 'unobserved' in plan()['state'] and not dest.exists()
    rows[2]['chosen'] = '1:0'
    frozen = plan()
    assert len(frozen['deep_question_ids']) == frozen['deep'] == 2
    rows.reverse()
    assert plan() == frozen
    args = (dest/'seed-7-square/matched.args').read_text().splitlines()
    assert args[args.index('--actions')+1] == '--seeds'
    assert frozen['expected_trace'] == 'trace'
