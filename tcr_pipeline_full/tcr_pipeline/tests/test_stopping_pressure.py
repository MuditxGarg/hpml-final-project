import json

import pytest

import stopping_pressure as study


def adaptive(waiting, risk=.15):
    stop = risk is not None and risk <= (.20 if waiting else .10)
    reads = [dict(b=256, tokens=6, terminal=False, waiting=waiting, pressure=int(bool(waiting)),
                  key='3' if risk is not None else '2', risk=risk)]
    if not stop:
        reads.append(dict(tokens=3, terminal=True, key='1'))
    return dict(readouts=reads, draft_key='3', selected_budget=256 if stop else None,
                draft_tokens=104, policy_thought=256 if stop else 312,
                observed_generated_thought=312, observed_lookahead=56 if stop else 0)


def test_boundaries_and_missing_pressure_are_distinguished():
    rule = [.1, .2]
    assert study.adaptive_events(adaptive(5, .1), rule) == {'busy': 1}
    assert study.adaptive_events(adaptive(5, .2), rule) == dict(busy=1, sensitive=1, earlier_vs_light=1)
    assert study.adaptive_events(adaptive(0), rule) == dict(light=1, sensitive=1, continued_vs_busy=1)
    assert study.adaptive_events(adaptive(None), rule) == dict(missing=1, sensitive_missing=1)
    assert study.adaptive_events(adaptive(0, None), rule) == {'light': 1}
    assert study.adaptive_events(adaptive(5, .21), rule) == {'busy': 1}
    inconsistent = adaptive(0)
    inconsistent['readouts'][0]['pressure'] = 1
    with pytest.raises(ValueError, match='scheduler'):
        study.adaptive_events(inconsistent, rule)
    after_stop = adaptive(5)
    after_stop['readouts'].append(dict(terminal=True))
    with pytest.raises(ValueError, match='after a stopping'):
        study.adaptive_events(after_stop, rule)


def test_charge_draft_probes_and_stream_lookahead_once():
    assert sum(study.tokens(adaptive(5)).values()) == 312 + 104 + 6
    assert sum(study.tokens(adaptive(0)).values()) == 312 + 104 + 6 + 3
    assert sum(study.tokens(dict(lanes=[dict(thought=0, readout=0, draft=105)] * 4)).values()) == 420
    inconsistent = adaptive(5)
    inconsistent['observed_lookahead'] = 0
    with pytest.raises(ValueError, match='lookahead'):
        study.tokens(inconsistent)


def test_multiple_disagreements_on_one_question_are_clustered():
    profiles = {p: {(q, i): dict(budget=2048, thinking=1700, paid=1900, correct=1)
                    for q in ('a', 'b') for i in range(16)} for p in study.PROFILES}
    for i in range(4):
        profiles['busy']['a', i].update(budget=1024, thinking=1024, paid=1224)
    result = study.panel(profiles, ['a', 'b'])
    assert result['affected_questions'] == 1 and result['changed_paths'] == 4
    assert result['no_change_probability'] == .75
    assert result['mean_generated_saved'] == 676 / 8
    profiles['light_busy_light']['a', 7].update(budget=512)
    with pytest.raises(ValueError, match='envelope'):
        study.panel(profiles, ['a', 'b'])


def test_archived_early_answer_and_terminal_readout_are_checked():
    answers = {str(k): dict(key='5', ok=True, ft=7) for k in (0, *study.READS, 2048)}
    trace = dict(L=590, b=answers)
    row = dict(stop_readout='512', native_thinking=590, used_thinking=512, readouts=2,
               paid_readout=14, paid_draft=7, n_draft=1, correct=1, full_correct=1, emitted_key='5', full_key='5')
    assert study.archived_row(row, trace)['paid'] == 533
    answers['0']['key'] = None
    with pytest.raises(ValueError, match='draft-confirmed'):
        study.archived_row(row, trace)
    row.update(stop_readout='terminal', used_thinking=590, readouts=3, paid_readout=21)
    assert study.archived_row(row, trace)['paid'] == 618
    row['readouts'] = 2
    with pytest.raises(ValueError, match='charge'):
        study.archived_row(row, trace)


def test_reselects_strongest_arm_on_each_block_resample():
    data = {}
    for b in range(6):
        data[b, 'fast'] = [8 if b < 3 else 2, 10]
        data[b, 'deep'] = [2 if b < 3 else 8, 10]
        data[b, 'selected-light'] = [4, 10]
        data[b, 'selected-busy'] = [3, 10]
        data[b, 'adaptive'] = [6, 10]
    result = study.paired_rates(data, ['fast', 'deep'], ['selected-light', 'selected-busy'])
    assert result['fixed']['difference'] == pytest.approx(.1)
    assert result['fixed']['lower95'] < 0
    assert result['constant_pressure']['lower95'] == pytest.approx(.2)


def test_complete_synthetic_run_and_tamper_detection(tmp_path):
    def save(name, row):
        (tmp_path / name).write_text(json.dumps(row))
    lock, plan, _, ids = study.locked_inputs()
    with pytest.raises(ValueError, match='incomplete'):
        save('status.json', dict(status='running'))
        study.live(tmp_path)
    save('status.json', dict(status='complete'))
    save('run-identity.json', dict(lock=lock))
    save('calibration.json', dict(background=24))
    journal = {}
    grid = [f'fixed-{n}-{b}' for n in plan['fixed_widths'] for b in plan['fixed_budgets']]
    for b in range(6):
        for arm in grid + plan['other_controls'] + ['adaptive']:
            targets = []
            for i, q in enumerate(ids[28+12*b:40+12*b]):
                if arm in grid:
                    request = dict(lanes=[dict(thought=0, readout=0, draft=3)] * int(arm.split('-')[1]))
                else:
                    request = adaptive(i % 2)
                targets.append(dict(q=q, latency=5, correct=True, on_time=True, **request))
            name = f'block-{b}-{arm}.json'
            save(name, dict(arm=arm, block=b, gpu_seconds=12, errors=0, correct_on_time=12,
                            targets=targets, background=[{}] * 24))
            journal[name] = study.digest(tmp_path / name)
    save('cell-hashes.json', journal)
    ref = dict(difference=0., lower95=0.)
    save('summary.json', dict(complete_cells=180, valid=True, pass_live=False,
                              fixed_grid_only=ref, all_comparators=ref))
    report = study.live(tmp_path)
    assert report['questions']['earlier_vs_light'] == 36
    assert report['blocks']['sensitive'] == 6
    assert report['paired']['rates']['adaptive'] == 1
    assert not report['registered_pass']
    save('block-0-adaptive.json', {})
    with pytest.raises(ValueError, match='digest'):
        study.live(tmp_path)
