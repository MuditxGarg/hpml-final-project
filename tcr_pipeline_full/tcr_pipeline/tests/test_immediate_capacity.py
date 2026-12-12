from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'cluster'))
import cache_budget_sweep
import recorded_arrivals
from immediate_capacity import RATES, counts_for_panel, panel_blocks
from report_immediate_capacity import capacity_decision


def test_fractional_reference_rate_and_recovery_are_exact_and_counterbalanced():
    plans=[counts_for_panel(i) for i in range(4)]
    for plan in plans:
        q=plan['r725']
        assert sum(q[::2])/100==7.25 and sum(q[1::2])/100==2.51
        assert all(low<mid<high for low,mid,high in zip(plan['r700'],q,plan['r750']))
    assert len({p['r725'] for p in plans})==4
    assert sum(p['r725'][0] for p in plans)==sum(p['r725'][2] for p in plans)
    assert sum(p['r725'][1] for p in plans)==sum(p['r725'][3] for p in plans)


def test_rate_order_covers_each_position_for_both_shares():
    seeds=[100,101,102,103]
    blocks=panel_blocks(seeds)
    assert len({(b['seed'],b['load'],b['share']) for b in blocks})==24
    for seed in seeds:
        panel=[b for b in blocks if b['seed']==seed]
        assert all(b['order']==['immediate'] for b in panel)
        assert all(left['share']!=right['share'] for left,right in zip(panel,panel[1:]))
    for s in (10,20):
        orders=[[b['load'] for b in blocks if b['share']==s and b['seed']==seed] for seed in seeds]
        assert all(set(position)==set(RATES) for position in zip(*orders))


def test_quarter_specific_thinning_preserves_legacy_waveform_and_nested_ids(monkeypatch):
    events=[dict(id='warm',stream='background',measured=False,phase='warmup')]
    for i,count in enumerate(cache_budget_sweep.LOADS['high']*2):
        phase=f'interval-{i+1}'
        events.extend(dict(id=f'{i}-{j}',stream='background',measured=True,phase=phase) for j in range(count))
        events.append(dict(id=f'target-{i}',stream='target',measured=True,phase=phase))
    monkeypatch.setattr(cache_budget_sweep,'arrival_block',lambda *a,**k: {})
    monkeypatch.setattr(recorded_arrivals,'recorded_block',lambda *a: (dict(events=events),None))
    cal=dict(light_rate_rps=3.,reference_budget=1024)
    inputs=(37,[],[],[],[],cal)
    traces=cache_budget_sweep.build_traces(*inputs,dict(legacy=(375,130),**counts_for_panel(1)))
    assert traces['legacy']['events']==traces['r750']['events']
    ids=lambda t:{e['id'] for e in t['events']}
    assert ids(traces['r700'])<ids(traces['r725'])<ids(traces['r750'])
    assert [sum(e['phase']==f'interval-{q}' and e['stream']=='background' for e in traces['r725']['events'])
            for q in range(1,5)]==list(counts_for_panel(1)['r725'])
    for invalid in [(1,2,3),(350,121,400,126)]:
        with pytest.raises(ValueError,match='counts'):
            cache_budget_sweep.build_traces(*inputs,{'bad':invalid})


def test_repeated_anchor_and_nonmonotonic_results_cannot_extend_the_supported_range():
    decision=capacity_decision(dict(r700=16,r725=16,r750=16),15)
    assert decision['highest_supported']=='r725' and decision['first_unsupported']=='r750'
    assert decision['fully_passing_this_run']==list(RATES) and not decision['reference_repeatedly_passing']
    assert capacity_decision(dict(r700=16,r725=16,r750=16),16)['highest_supported']=='r750'
    broken=capacity_decision(dict(r700=15,r725=16,r750=14),14)
    assert broken['highest_supported'] is None and broken['nonmonotonic']
    with pytest.raises(ValueError):
        capacity_decision(dict(r700=16,r725=17,r750=14),14)
