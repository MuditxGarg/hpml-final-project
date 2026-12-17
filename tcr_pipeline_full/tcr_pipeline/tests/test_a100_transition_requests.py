import gzip
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'cluster'))
import a100_transition_requests as study


def test_archived_first_minute_and_binning_sensitivity():
    actual = study.report(study.ARCHIVE)
    assert study.encode(actual) == (study.ARCHIVE.parent/'first-minute.json').read_bytes()
    assert 'observed_pairs' not in actual
    t = actual['telemetry']
    assert t['offered_per_arm'] == {'light':375,'first_60s':110,'rest_of_contention':265}
    assert t['below_threshold_at_offer'] == {
        'first_60s':{'previous_bin':30,'including_offer_bin':29},
        'rest_of_contention':{'previous_bin':0,'including_offer_bin':0}}
    assert [r['offers_before_first_mean_crossing'] for r in t['by_seed'].values()] == [7,7,4,3,8]
    assert t['bounds_from_phase_totals'][study.SWITCH]['possible_in_first_60s'] == [0,14]
    assert t['bounds_from_phase_totals'][study.DIRECT]['possible_in_first_60s'] == [0,3]


def small_pairs():
    schedule = {(7,'a'):(220,'light'),(7,'b'):(280,'first_60s'),(7,'c'):(330,'rest_of_contention')}
    rows = []
    for arm in (study.SWITCH,study.DIRECT):
        for (_,q),(t,p) in schedule.items():
            missed = arm==study.DIRECT and q=='c'
            late = arm==study.SWITCH and q=='b'
            rows.append(dict(question=q, seed=7, status='drop' if missed else 'completed', correct=int(not missed),
                        latency_s=None if missed else 25 if late else 5, correct_loose=int(not (late or missed)),
                        policy=study.SWITCH if arm==study.SWITCH else None, n=1,budget=0,rate='square',
                        chosen=None if missed else '1:2048' if late else '1:0',
                        phase_rate='light' if p=='light' else 'contended', at_s=t))
    def grades(timely, correct):
        return dict(timely_correct=timely,eventual_correct=correct)
    archived = dict(by_seed={7:{study.SWITCH:grades(2,3),study.DIRECT:grades(2,2)}},
                    by_phase={study.SWITCH:{'light':grades(1,1),'contended':grades(1,2)},
                              study.DIRECT:{'light':grades(1,1),'contended':grades(1,1)}})
    return schedule, rows, archived


def test_observed_pairs_keeps_failed_offers_and_groups_actual_choices():
    schedule,rows,archived = small_pairs()
    result = study.paired_requests(rows[::-1],schedule,19.1,archived)
    first,rest = result['first_60s'],result['rest_of_contention']
    assert first['switch_deep_correct_but_late']==first['direct_only_timely_when_switch_deep']==1
    assert first['paired_late_correct_rate_difference']==1 and first['paired_timely_accuracy_difference']==-1
    assert rest['switch_only_timely']==rest['offered_pairs']==1
    rows.append(rows[0])
    with pytest.raises(ValueError,match='Duplicate'):
        study.paired_requests(rows,schedule,19.1,archived)


def test_timestamps_order_and_published_grades_are_verified():
    schedule,rows,archived = small_pairs()
    with pytest.raises(ValueError, match='Missing matched'):
        study.paired_requests(rows[:-1],schedule,19.1,archived)
    rows[0]['at_s'] += 3
    with pytest.raises(ValueError, match='Offer disagrees'):
        study.paired_requests(rows,schedule,19.1,archived)
    for r in rows:
        del r['at_s']
    with pytest.raises(ValueError, match='Question order'):
        study.paired_requests(rows[::-1],schedule,19.1,archived)
    assert study.paired_requests(rows,schedule,19.1,archived)['first_60s']['offered_pairs']==1
    rows[0].update(correct=0,correct_loose=0)
    with pytest.raises(ValueError,match='Seed grades'):
        study.paired_requests(rows,schedule,19.1,archived)


def test_raw_cell_fallback_grades_a_recorded_answer(tmp_path,monkeypatch):
    cellpath=tmp_path/'seed-7-square'
    cellpath.mkdir()
    fname='cell-2-P-kv-switch'
    cell=dict(arm=study.SWITCH,name=f'historical/{cellpath.name}/{fname}',scored=dict(seed=7))
    gold=tmp_path/'gold.json'
    gold.write_text(json.dumps({'q':'2'}))
    monkeypatch.setattr(study,'GOLD',gold)
    r=dict(stream='target',measured=True,question_id='q',phase_rate='contended',at_s=282.0,
           status='completed',latency_s=24.0,pred='2',n=1,budget=2048)
    with gzip.open(cellpath/(fname+'.jsonl.gz'),'wt') as stream:
        stream.write(json.dumps(dict(r,stream='background'))+'\n'+json.dumps(r)+'\n')
    hashes={}
    def grade(gold_answer, prediction):
        assert gold_answer == prediction == '2'
        return True
    row, = study.raw_rows(tmp_path,[cell],hashes,verifier=grade)
    assert row['chosen']=='1:2048' and row['correct']==1 and row['at_s']==282
    assert set(hashes)=={'gold.json',f'{cellpath.name}/{fname}.jsonl.gz'}


def test_original_trace_question_clocks_are_cross_checked(tmp_path):
    with ZipFile(study.ARCHIVE) as z:
        config=json.loads(z.read('source.json'))['config']
    ids=[q['id'] for q in json.loads(study.PLAN.read_text())['questions']]
    schedule=study.offer_schedule(config,ids)
    for seed in config['arguments']['seeds']:
        dest=tmp_path/f'seed-{seed}-square'
        dest.mkdir()
        events=[dict(stream='target',measured=True,question_id=q,at_s=t) for (s,q),(t,_) in schedule.items() if s==seed]
        (dest/'trace.json').write_text(json.dumps(dict(events=events)))
    assert study.check_run_files(tmp_path,config,schedule,{})
    events[0]['at_s'] += .1
    (dest/'trace.json').write_text(json.dumps(dict(events=events)))
    with pytest.raises(ValueError,match='trace differs'):
        study.check_run_files(tmp_path,config,schedule,{})
