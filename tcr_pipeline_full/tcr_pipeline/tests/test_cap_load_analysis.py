"""Recent-load classification and paired question inference for the cap experiment."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'cluster'))
from analyze_cap_load import ARMS, classify, estimate


def test_recent_load_uses_past_background_and_breaks_ties_reproducibly():
    def bg(t, measured=True):
        return dict(stream='background',at_s=t,measured=measured)
    def target(t, q):
        return dict(stream='target',at_s=t,measured=True,question_id=q)
    events = [bg(0,False), target(10,'a'), bg(10), bg(11), target(12,'b'),
              bg(12), target(21,'c'),target(21,'d')]
    ranked = classify(events, 42)
    assert {q:v['recent_background'] for q,v in ranked.items()} == {'a':1,'b':2,'c':2,'d':2}
    assert not ranked['a']['busier'] and sum(v['busier'] for v in ranked.values())==2
    assert classify(events[::-1],42)==ranked


def test_load_interactions_keep_each_questions_repeats_paired():
    rows = [dict(panel=p,question=q,arm=arm,busier=busy,timely=win,gpu_s=cost)
            for p in (1,2) for q in (str(p)+'a',str(p)+'b') for busy in (0,1)
            for arm,win,cost in zip(ARMS,(1,1,1-busy),(1.,.8 if busy else 1.,1.))]
    result = estimate(rows,draws=200)
    cap = result['contrasts']['cap-only']
    final = result['contrasts']['cap-plus-final']
    assert cap['relative_efficiency']['busier_minus_quieter']['ci95'] == pytest.approx([.25,.25])
    assert final['accuracy']['busier_minus_quieter']['ci95'] == pytest.approx([-1.,-1.])
    assert result['conditions']['busier']['cap-plus-final']['timely']==0
    with pytest.raises(ValueError,match='balanced'):
        estimate(rows[1:],draws=10)
