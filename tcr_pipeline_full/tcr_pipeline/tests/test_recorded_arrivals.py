import json
import types

import pytest

import load_policy
import matched_real_answers as matched
from real_answer_validation import generate_sample
from test_matched_real_answers import questions
from test_real_answer_validation import Tokenizer
from test_sustained_calibration import fake_server  # noqa: F401


def test_capped_generation_stops_after_one_call_and_charges_the_prefix():
    calls = []
    def send(body, timeout):
        calls.append(body)
        return dict(choices=[dict(text='unfinished', finish_reason='length')], usage=dict(completion_tokens=3))
    value = generate_sample({'nothinking':'p'}, 0, 8, Tokenizer(), send, 5., shallow_cap=3)
    assert len(calls) == 1 and calls[0]['max_tokens'] == 3 and not calls[0]['ignore_eos']
    assert value['status'] == 'completed' and value['cap_hit'] and value['pred'] is None
    assert value['completion_tokens'] == 3 and len(value['stages']) == 1
    for action in ('1:20+cap@3', '1:0+cap@0', '1:0+cap@2048', '1:0+other@1'):
        with pytest.raises(ValueError):
            load_policy.parse_action(action)
    with pytest.raises(ValueError):
        generate_sample({'nothinking':'p'}, 0, 8, Tokenizer(), send, 5., shallow_cap=3, shallow_final_after=3)


def test_recorded_blocks_use_requested_order_slots_and_subset(fake_server, tmp_path, monkeypatch):
    monkeypatch.setattr(matched, 'load_tokenizer', lambda model, revision: Tokenizer())
    cohort = questions(4)
    order = ['cap-only', [0, 0], [1, 0], 'cap-plus-final']
    frozen = dict(source={'test':'recorded'}, targets_per_block=2, measurement_intervals=2,
                  blocks={'7':dict(order=order, arrivals=[[0.,'q0'], [.02,None], [.51,'q2'], [.91,None]])})
    files = dict(plan=dict(questions=cohort), prompts=cohort+[dict(id='bg', thinking='p', nothinking='p')],
                 lengths={'40':[40]}, hardware={'device':'fake'}, arrivals=frozen,
                 policies=[dict(name='cap-only',kind='mixture',shares={'1:0+cap@1024':1.}),
                           dict(name='cap-plus-final',kind='mixture',shares={'1:0+final@1024':1.})],
                 calibration=dict(status='complete', reference_budget=40, light_rate_rps=2., contended_rate_rps=8.,
                                  latency_targets_s=[2.,4.]), gold={q['id']:'1' for q in cohort})
    for name, value in files.items():
        (tmp_path/(name+'.json')).write_text(json.dumps(value))
    out = tmp_path/'run'
    args = ['run','--url',fake_server,'--model','fake','--out',str(out),'--no-gpu','--seeds','7',
            '--actions','1:0','--recorded-arrivals',str(tmp_path/'arrivals.json'),'--target-fraction','1',
            '--warmup','0','--timeout','5','--idle-stable','.05','--metrics-interval','.02','--hardware-json',str(tmp_path/'hardware.json')]
    for name in ('plan','calibration','prompts','lengths','policies'):
        args.extend(['--'+name,str(tmp_path/(name+'.json'))])
    matched.main(args)
    manifest = json.loads((out/'manifest.json').read_text())
    block = out/manifest['completed'][0]
    assert manifest['targets_per_block'] == 2 and manifest['questions'] == 4
    assert json.loads((block/'order.json').read_text()) == order
    trace = json.loads((block/'trace.json').read_text())
    assert [r['at_s'] for r in trace['events']] == pytest.approx([0.,.005,.1275,.2275])
    assert [r['question_id'] for r in trace['events'] if r['stream']=='target'] == ['q0','q2']
    for cell in json.loads((block/'cells.json').read_text()):
        records = [json.loads(l) for l in (block/(cell['cell']+'.jsonl')).read_text().splitlines()]
        assert [r['at_s'] for r in records] == [r['at_s'] for r in trace['events']]
        if cell['policy'] == 'cap-only':
            for row in (r for r in records if r['stream']=='target'):
                assert matched.recorded_action(row) == '1:0+cap@1024'
                assert len(row['parts'][0]['stages']) == 1
    matched.score(types.SimpleNamespace(out=str(out),gold=str(tmp_path/'gold.json'),draws=20),verifier=lambda g,p:g==p)
    scores = [json.loads(line) for line in (out/'scored.jsonl').read_text().splitlines()]
    assert len(scores) == 6 and {r['chosen'] for r in scores} == {'1:0','1:0+cap@1024','1:0+final@1024'}
    manifest['status'] = 'interrupted'
    (out/'manifest.json').write_text(json.dumps(manifest))
    frozen['blocks']['7']['arrivals'][1][0] = .03
    (tmp_path/'arrivals.json').write_text(json.dumps(frozen))
    with pytest.raises(SystemExit, match='recorded_arrivals_sha256'):
        matched.main(['resume','--out',str(out)])
