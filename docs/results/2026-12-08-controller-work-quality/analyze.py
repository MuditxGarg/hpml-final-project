"""Offline workload/quality analysis; observed comparisons never spliced into counterfactual runs."""
import csv, json, hashlib
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent

def read(k):
    return list(csv.DictReader((ROOT/'evidence'/f'{k}.csv').open()))
def flag(r,k): return r[k] in ('True','1')
def key(r): return (r['seed'],r['question'])
def indexed(rs):
    d={key(r):r for r in rs};assert len(d)==len(rs);return d

def compare(a,b,label):
    a,b=indexed(a),indexed(b);assert a.keys()==b.keys()
    ks=sorted(a);n=len(ks);rng=np.random.default_rng(20261208)
    out={'comparison':label,'n':n,'panels':len({k[0] for k in ks})}
    for metric in ['correct','timely']:
        base=np.array([flag(a[k],metric) for k in ks],dtype=int)
        alt=np.array([flag(b[k],metric) for k in ks],dtype=int);delta=alt-base
        draws=np.zeros(10000)
        for seed in sorted({k[0] for k in ks}):
            v=delta[[i for i,k in enumerate(ks) if k[0]==seed]]
            draws+=v[rng.integers(0,len(v),(10000,len(v)))].sum(axis=1)
        out[metric]={'base':int(base.sum()),'alternative':int(alt.sum()),'gains':int((delta==1).sum()),'losses':int((delta==-1).sum()),'delta_pp':float(delta.mean()*100),'conditional_ci95_pp':(np.quantile(draws/n*100,[.025,.975])).tolist()}
    base_t=sum(float(r['tokens']) for r in a.values());alt_t=sum(float(r['tokens']) for r in b.values())
    out.update(base_target_tokens=base_t,alternative_target_tokens=alt_t,target_output_change_pct=100*(alt_t/base_t-1))
    return out


def main():
    sources=json.loads((ROOT/'sources.json').read_text())
    for k,v in sources['sources'].items(): assert hashlib.sha256((ROOT/'evidence'/f'{k}.csv').read_bytes()).hexdigest()==v['sha256']
    rt=read('routing_targets');rc=read('routing_conditions');ct=read('cache_targets');cc=read('cache_conditions');qt=read('queued_targets');qc=read('queued_cells')
    actual=[];curves=[];selection=[]
    for share in ['10','20']:
        rows=[r for r in rt if r['stage']=='routing' and r['share']==share]
        conditions={r['policy']:r for r in rc if r['stage']=='routing' and r['share']==share}
        fixed=indexed([r for r in rows if r['policy']=='2048']);total=float(conditions['2048']['all_output_tokens'])
        assert sum(int(r['tokens']) for r in fixed.values())==int(conditions['2048']['target_tokens'])
        for base,alt in [('2048','queue-midpoint'),('2048','blind-midpoint'),('blind-midpoint','queue-midpoint')]:
            res=compare([r for r in rows if r['policy']==base],[r for r in rows if r['policy']==alt],f'Routing {share}%: {alt} vs {base}')
            res.update(study='routing',share=int(share),base=base,alternative=alt,
                goodput_change_pct=100*(float(conditions[alt]['goodput'])/float(conditions[base]['goodput'])-1),
                server_output_change_pct=100*(float(conditions[alt]['all_output_tokens'])/float(conditions[base]['all_output_tokens'])-1),
                alternative_background_passes=int(conditions[alt]['pass_quarters']))
            actual.append(res)
        for budget in [256,512,768,1024,1536,2048]:
            long=[r for r in fixed.values() if int(r['tokens'])>budget];tail=sum(int(r['tokens'])-budget for r in long)
            curves.append(dict(share=int(share),budget=budget,n=len(fixed),long=len(long),tail_tokens=tail,
                tail_server_output_pct=100*tail/total,correct_exposed=sum(flag(r,'correct') for r in long),
                correct_exposed_pp=100*sum(flag(r,'correct') for r in long)/len(fixed)))
        tail={k:max(0,int(r['tokens'])-1536) for k,r in fixed.items()}
        for policy in ['queue-midpoint','blind-midpoint']:
            policy_rows=indexed([r for r in rows if r['policy']==policy]);assert policy_rows.keys()==fixed.keys()
            selected=[k for k,r in policy_rows.items() if r['action']=='1:0+cap@1536']
            random_tail=0;oracle_tail=0
            for seed in sorted({k[0] for k in fixed}):
                vals=[v for k,v in tail.items() if k[0]==seed];q=sum(k[0]==seed for k in selected)
                random_tail+=q/len(vals)*sum(vals);oracle_tail+=sum(sorted(vals,reverse=True)[:q])
            selection.append(dict(share=int(share),policy=policy,n=len(fixed),selected=len(selected),
                long_selected=sum(tail[k]>0 for k in selected),long_total=sum(v>0 for v in tail.values()),
                selected_tail_tokens=sum(tail[k] for k in selected),all_tail_tokens=sum(tail.values()),
                selected_tail_server_pct=100*sum(tail[k] for k in selected)/total,
                random_expected_tail_server_pct=100*random_tail/total,
                hindsight_quota_tail_server_pct=100*oracle_tail/total,
                correct_exposed_selected=sum(flag(fixed[k],'correct') and tail[k]>0 for k in selected)))
    for load in ['low','medium','high']:
        for cache in ['1','2']:
            rows=[r for r in ct if r['load']==load and r['cache']==cache]
            cond={r['budget']:r for r in cc if r['load']==load and r['cache']==cache}
            res=compare([r for r in rows if r['budget']=='2048'],[r for r in rows if r['budget']=='1536'],f'Cache sweep {load}, cache x{cache}: 1536 vs 2048')
            res.update(study='cache',load=load,cache=int(cache),goodput_change_pct=100*(float(cond['1536']['goodput'])/float(cond['2048']['goodput'])-1),alternative_background_passes=int(cond['1536']['pass_quarters']))
            actual.append(res)
    for base,alt in [('1:0','midpoint-cap'),('blind-midpoint','queue-midpoint')]:
        res=compare([r for r in qt if r['arm']==base],[r for r in qt if r['arm']==alt],f'Queued 480: {alt} vs {base}')
        gp={};tok={}
        for arm in [base,alt]:
            cells=[r for r in qc if r['arm']==arm]
            gp[arm]=sum(float(r['timely_bg'])+float(r['timely_target']) for r in cells)/sum(float(r['wall_s']) for r in cells)
            tok[arm]=sum(float(r['tokens']) for r in cells)
        res.update(study='queued',base=base,alternative=alt,goodput_change_pct=100*(gp[alt]/gp[base]-1))
        actual.append(res)
    result=dict(source_commit=sources['commit'],actual_comparisons=actual,hypothetical_tail_curves=curves,hypothetical_selection=selection,
        warnings=['Tail estimates hold realized fixed-run trajectories constant; no GPU/throughput bound.', 'Correct-exposed is not lost accuracy.','Question bootstrap CIs are conditional on panels and runs; no full serving variability.','No cross-policy response splicing or simulated latency.'])
    (ROOT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    for name,rows in [('tail_curves',curves),('selection',selection)]:
        with (ROOT/f'{name}.csv').open('w') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    flat=[]
    for r in actual:
        q=r['correct']
        flat.append(dict(comparison=r['comparison'],n=r['n'],panels=r['panels'],target_output_change_pct=r['target_output_change_pct'],goodput_change_pct=r['goodput_change_pct'],eventual_delta_pp=q['delta_pp'],eventual_ci_low=q['conditional_ci95_pp'][0],eventual_ci_high=q['conditional_ci95_pp'][1],eventual_gains=q['gains'],eventual_losses=q['losses'],timely_delta_pp=r['timely']['delta_pp']))
    with (ROOT/'actual_comparisons.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
    for r in actual: print(r['comparison'], 'tokens',round(r['target_output_change_pct'],2),'goodput',round(r['goodput_change_pct'],2),'quality',r['correct'])
    print('selection',json.dumps(selection,indent=2))

if __name__=='__main__':main()
