import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
R=Path(__file__).resolve().parent
D=json.loads((R/'results.json').read_text()); F=R/'figures';F.mkdir(exist_ok=True)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold','pdf.fonttype':42})
BLUE='#2563a6';ORANGE='#d27822';GREEN='#24816b'
def save(fig,name):
    fig.savefig(F/(name+'.png'),dpi=180,facecolor='white');fig.savefig(F/(name+'.pdf'),facecolor='white');plt.close(fig)
# Actual observations only, separate cohorts never pooled.
rs=[r for r in D['actual_comparisons'] if r['study']=='cache' or (r['study']=='queued' and r['alternative']=='midpoint-cap')]
labels=[(f"{r['load'].capitalize()}, cache ×{r['cache']}\n192 paired questions" if r['study']=='cache' else 'Sustained queue\n480 paired questions') for r in rs]
y=np.arange(len(rs));fig,ax=plt.subplots(1,2,figsize=(13.4,7.8),gridspec_kw={'width_ratios':[1.1,1]})
ax[0].barh(y-.16,[-r['target_output_change_pct'] for r in rs],height=.3,color=BLUE,label='Target output tokens saved (%)')
ax[0].barh(y+.16,[r['goodput_change_pct'] for r in rs],height=.3,color=ORANGE,label='Whole-server goodput change (%)')
ax[0].set_yticks(y,labels);ax[0].invert_yaxis();ax[0].axvline(0,color='#777',lw=.8);ax[0].set_xlim(-1,11)
ax[0].set_xlabel('Observed relative change (%)');ax[0].set_title('Token savings do not translate one-for-one');fig.legend(*ax[0].get_legend_handles_labels(),loc='upper left',bbox_to_anchor=(.19,.93),ncol=2,fontsize=10,frameon=False)
for i,r in enumerate(rs):
    q=r['correct'];val=q['delta_pp'];lo,hi=q['conditional_ci95_pp']
    ax[1].errorbar(val,i,xerr=[[val-lo],[hi-val]],fmt='o',color=GREEN,capsize=3)
    ax[1].text(6.3,i,f"{q['gains']} / {q['losses']}",va='center',fontsize=10)
ax[1].set_yticks(y,['']*len(y));ax[1].set_ylim(ax[0].get_ylim());ax[1].axvline(0,color='#777',lw=.8);ax[1].set_xlim(-6,9)
ax[1].set_xlabel('Eventual accuracy difference (percentage points)');ax[1].set_title('Observed quality changes, with uncertainty')
ax[1].text(6.3,-.65,'Gains / losses',fontsize=10)
fig.suptitle('ACTUAL PAIRED RUNS  |  Fixed cap: 1,536 versus 2,048 tokens',fontsize=16,x=.53)
fig.text(.025,.035,'Goodput = timely correct targets + timely background completions per full cell wall-second.\nQuality bars: 95% question-bootstrap intervals within panel, conditional on these runs. Workloads are separate; gains/losses are observed transitions.',fontsize=10)
fig.subplots_adjust(left=.19,right=.98,top=.81,bottom=.16,wspace=.18);save(fig,'01_observed_budget_quality')
# No observed throughput mixed into length accounting.
fig,ax=plt.subplots(figsize=(12,6.5));width=.18;x=np.arange(2)
labels=['Observed queue assignment','Observed random assignment','Expected random assignment','Hindsight best at same quota']
colors=[BLUE,'#6da2cc','#aab7c2',ORANGE]
for j,label in enumerate(labels):
    vals=[]
    for share in [10,20]:
        q=next(r for r in D['hypothetical_selection'] if r['share']==share and r['policy']=='queue-midpoint')
        b=next(r for r in D['hypothetical_selection'] if r['share']==share and r['policy']=='blind-midpoint')
        vals.append([q['selected_tail_server_pct'],b['selected_tail_server_pct'],q['random_expected_tail_server_pct'],q['hindsight_quota_tail_server_pct']][j])
    rect=ax.bar(x+(j-1.5)*width,vals,width,label=label,color=colors[j]);ax.bar_label(rect,fmt='%.2f%%',padding=3,fontsize=10)
ax.set_xticks(x,['10% target work\n627 target offers','20% target work\n1,260 target offers']);ax.set_ylim(0,1.6)
ax.set_ylabel('Selected tail / all fixed-run output tokens (%)')
ax.set_title('FIXED-TRACE HYPOTHESIS  |  Even hindsight selects little total work',fontsize=15,pad=18)
ax.legend(ncol=2,loc='upper left',fontsize=10)
fig.text(.05,.035,'All bars apply selection to fixed-2,048 output lengths, with one-third of targets selected per panel.\nThey are NOT measured token savings, latency gains or GPU-time bounds. Hindsight uses future lengths; background output is held fixed.',fontsize=10)
fig.subplots_adjust(bottom=.23,top=.88,left=.1,right=.98);save(fig,'02_selection_headroom')
# Budget sensitivity: exposure, not a fictional accuracy curve.
fig,axs=plt.subplots(1,2,figsize=(13,6.6))
for share,color in [(10,BLUE),(20,ORANGE)]:
    rows=sorted([r for r in D['hypothetical_tail_curves'] if r['share']==share],key=lambda r:r['budget'])
    b=[r['budget'] for r in rows]
    axs[0].plot(b,[r['tail_server_output_pct'] for r in rows],'-o',color=color,label=f'{share}% target work')
    axs[1].plot(b,[r['correct_exposed_pp'] for r in rows],'-o',color=color,label=f'{share}% target work')
for ax in axs:
    ax.set_xticks([256,512,768,1024,1536,2048]);ax.tick_params(axis='x',rotation=35);ax.set_xlabel('Hypothetical output cap (tokens)');ax.grid(axis='y',alpha=.2);ax.legend(fontsize=10)
axs[0].set_ylabel('Removed tail / all server output (%)');axs[0].set_title('More aggressive caps expose more work')
axs[1].set_ylabel('Correct answers exposed / all targets (%)');axs[1].set_title('But more correct full answers exceed the cap')
fig.suptitle('POST-HOC SENSITIVITY  |  Apply a cap to every fixed-run target',fontsize=16)
fig.text(.04,.035,'Exposure means the full correct output is longer than the cap; it is NOT a measured accuracy loss.\nWe do not know whether its answer appeared before the cap. Curves hold generated sequences and background output fixed; no latency is simulated.',fontsize=10)
fig.subplots_adjust(left=.075,right=.98,top=.86,bottom=.24,wspace=.25);save(fig,'03_budget_exposure')
print('Wrote three PNG/PDF figure pairs.')
