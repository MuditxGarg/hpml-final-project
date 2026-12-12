from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'cluster'))
from load_policy import Quota
from prepare_queued_midpoint import arrival_block, cell_orders
from pressure_workload import WAITING, qualifies, queue_evidence


def chooser(mode, count=2):
    return Quota(dict(name=mode,mode=mode,limited_count=count,standard='1:0',limited='1:0+cap@1536'))


def test_online_quota_is_exact_and_resets_on_each_cell():
    keys=list('abcdef')
    cell=chooser('queue').for_cell(keys,10)
    empty=dict(waiting=0,age_s=0)
    results=[cell.choose(empty,10,q) for q in keys]
    assert [len(a)>2 for a,_ in results]==[False]*4+[True]*2
    assert [cell.decision_index(q) for q in keys]==list(range(6))
    assert results[-1][1]=='quota override to limited'
    assert cell.choose(None,10,'a')==results[0]
    other=chooser('queue').for_cell(keys,10)
    assert other.choose(None,10,'a')[1]=='no fresh signal'
    assert other.choose(dict(waiting=1,age_s=0),10,'b')[1]=='queue occupied'
    assert other.choose(dict(waiting=2,age_s=0),10,'c')[1]=='quota override to standard'
    with pytest.raises(ValueError):other.choose(empty,11,'a')


def test_blind_quota_does_not_depend_on_order_or_queue():
    keys=[str(i) for i in range(48)]
    a,b=(chooser('blind',16).for_cell(keys,20) for _ in range(2))
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes=list(pool.map(lambda q:a.choose(None,20,q),keys))
    other={q:b.choose(dict(waiting=123,age_s=0),20,q) for q in reversed(keys)}
    assert sum(len(x[0])==4 for x in outcomes)==16
    assert dict(zip(keys,outcomes))==other
    assert len({a.decision_index(q) for q in keys})==48


def test_balanced_orders_and_pressure_inputs():
    orders=[[str(x) for x in v] for v in cell_orders()]
    assert len(set(map(tuple,orders)))==10
    assert all(set(Counter(row[i] for row in orders).values())=={2} for i in range(5))
    counts=Counter(pair for row in orders for pair in zip(row,row[1:]))
    assert len(counts)==20 and set(counts.values())=={2}
    def counts_for(level):
        slots=arrival_block(123,list(map(str,range(48))),level,orders[0],1)['arrivals']
        return [x for x in slots if x[1] is not None],Counter(int(4*t) for t,q in slots if q is None)
    a,x=counts_for(130);b,y=counts_for(175)
    assert a==b and list(sorted(x.items()))==[(0,260),(1,100),(2,260),(3,100)]
    assert y[0]==350 and y[1]==100


def test_verified_pressure_needs_coverage_continuous_wait_and_recovery():
    phases=[dict(phase=f'interval-{j+1}',start_s=j*32,end_s=(j+1)*32) for j in range(4)]
    def series(wait_fn):
        return [dict(at_s=i,metrics={WAITING:wait_fn(i)}) for i in range(128)]
    positive=series(lambda t:int(t<22 or 66<=t<90))
    check=queue_evidence(positive,phases)
    bg=[dict(status='completed')]*200
    assert qualifies(check,bg)
    assert check[0]['longest_wait_s']==21
    assert not qualifies(queue_evidence(positive[:90],phases),bg)
    assert not qualifies(queue_evidence(series(lambda t:int(t%2==0)),phases),bg)
    assert not qualifies(queue_evidence(series(lambda t:1),phases),bg)
    assert not qualifies(check,bg+[dict(status='drop')])


def test_faster_gpu_scaling_preserves_all_target_slots_and_duration(tmp_path):
    from controller_study import read,sha,write
    from pressure_workload import active_workloads
    ids=[str(i) for i in range(48)]
    bundle=tmp_path/'bundle'
    (bundle/'cohort').mkdir(parents=True)
    write(bundle/'cohort/plan.json',{'panels':[ids]})
    name='arrivals-130.json'
    block=arrival_block(12,ids,130,cell_orders()[0],1)
    write(bundle/name,dict(source={},blocks={'12':block}))
    protocol=dict(target_fraction=.06,target_reference_ceiling=4.,pressure_qualification={'candidates':[{'layout':name,'high_multiplier':1.30}]})
    for rate,scale in [(4.,1.),(8.,2.)]:
        dest=tmp_path/str(rate);dest.mkdir()
        layouts,fraction=active_workloads(bundle,protocol,{'contended_rate_rps':rate},dest)
        assert 48/(fraction*rate)==pytest.approx(200.)
        new=read(layouts/name)['blocks']['12']['arrivals']
        assert [(t,q) for t,q in block['arrivals'] if q]==[(t,q) for t,q in new if q]
        assert sum(q is None for _,q in new)==scale*720
        assert read(dest/'active-layouts.json')['sha256'][name]==sha(layouts/name)
