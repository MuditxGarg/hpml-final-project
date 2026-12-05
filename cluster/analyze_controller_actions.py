"""Relate shortening decisions to the same questions' observed fixed-policy answer lengths."""
import csv
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

folder=Path(sys.argv[1]).resolve()
result=json.loads((folder/'result.json').read_text())
cohorts=defaultdict(lambda:defaultdict(dict))
with (folder/'targets.csv').open() as source:
    for row in csv.DictReader(source):
        if row['stage']=='routing':
            key=(int(row['share']),int(row['seed']))
            assignment=cohorts[key][row['policy']]
            if row['question'] in assignment:raise ValueError('Duplicate question within policy and panel')
            assignment[row['question']]=row
groups=defaultdict(list)
for (share,seed),policies in sorted(cohorts.items()):
    fixed=policies['2048']
    measured={q for q,r in fixed.items() if r['status'] in ('completed','no_answer')}
    long={q for q in measured if int(fixed[q]['tokens'])>1536}
    capped={}
    for policy in ('queue-midpoint','blind-midpoint'):
        if fixed.keys()!=policies[policy].keys():raise ValueError('Unmatched route sample')
        capped[policy]={q for q,r in policies[policy].items() if r['action']=='1:0+cap@1536'}
        assert 3*len(capped[policy])==len(fixed)
    groups[share].append(dict(seed=seed,total=len(fixed),completed_fixed=len(measured),fixed_over_1536=len(long),
        selected_per_router=len(capped['queue-midpoint']),
        selected_by_both=len(capped['queue-midpoint']&capped['blind-midpoint']),
        long_selected_by_queue=len(long&capped['queue-midpoint']),long_selected_by_random=len(long&capped['blind-midpoint'])))
conditions=[]
for share,panels in sorted(groups.items()):
    totals={field:sum(row[field] for row in panels) for field in panels[0] if field!='seed'}
    classifiers={}
    for name in ('queue-midpoint','blind-midpoint'):
        c=next(c for c in result['conditions'] if c['stage']=='routing' and c['policy']==name and c['share']==share)
        assert c['capped']==totals['selected_per_router']
        classifiers[name]=dict(capped=c['capped'],capped_with_positive_wait=c['capped_with_wait'],
            decisions_with_positive_wait=c['waiting_decisions'],quota_overrides=c['overrides'],stale_signals=c['stale'])
    conditions.append(dict(planned_share=share,**totals,observed_queue_signals=classifiers,panels=panels))
out=dict(measure='Fixed-run completion length above 1,536 for the same question and generation seed on the same panel.',
         scope='The association describes the observed fixed run. Batching can change the realized token sequence across policies.',
         analysis_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         target_file_sha256=hashlib.sha256((folder/'targets.csv').read_bytes()).hexdigest(),conditions=conditions)
(folder/'controller-actions.json').write_text(json.dumps(out,indent=2)+'\n')
for group in conditions:
    print(group['planned_share'],group['total'],group['fixed_over_1536'],group['selected_per_router'],
          group['long_selected_by_queue'],group['long_selected_by_random'],group['observed_queue_signals']['queue-midpoint'])
