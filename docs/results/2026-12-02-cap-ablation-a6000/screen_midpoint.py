"""Paired offline screen of a 1,536-token cap on earlier development questions."""
import hashlib
import json
from pathlib import Path

import numpy as np


def summarize(data):
    correct, tokens = data[...,0], data[...,1]
    baseline = 2
    return dict(accuracy_change=(correct-correct[...,baseline,None])/16,
                tokens_saved=1-tokens/tokens[...,baseline,None],
                relative_correct_per_token=(correct/tokens)/(correct[...,baseline,None]/tokens[...,baseline,None])-1)


def main():
    out = Path(__file__).resolve().parent
    repo = out.parents[2]
    cohort = json.loads((out/'cohort.json').read_text())
    development = sorted(cohort['excluded_ids'])
    assert not set(development) & {r['id'] for r in cohort['questions']}
    inputs = sorted((repo/'tcr_pipeline_full/tcr_pipeline/tcr_results/main/rollouts_nothink_cap').glob('chunk_*.json'))
    source = {r['id']:r['samples'] for path in inputs for r in json.loads(path.read_text())}
    if len(source)!=500 or any(len(source[q])!=16 for q in development):
        raise ValueError('Expected complete historical cap-check samples')
    caps = [1024,1536,2048]
    observations = np.array([[[sum(s['fin'] and s['ok'] and s['ft']<=cap for s in source[q]),
                               sum(min(cap,s['ft']) for s in source[q])] for cap in caps] for q in development],dtype=float)
    n = len(development)
    weights = np.random.default_rng(20261215).multinomial(n,[1/n]*n,size=10_000)
    observed = observations.mean(axis=0)
    sampled = (weights @ observations.reshape(n,-1)).reshape(-1,len(caps),2)/n
    point, boot = summarize(observed), summarize(sampled)
    report = {}
    for i,cap in enumerate(caps):
        metrics = {k:dict(value=float(p[i]),ci95=np.quantile(boot[k][:,i],[.025,.975]).tolist()) for k,p in point.items()}
        report[str(cap)] = dict(completed_correct=int(observations[:,i,0].sum()),tokens=int(observations[:,i,1].sum()),
                                accuracy=observed[i,0]/16,mean_tokens=observed[i,1]/16,**metrics)
    assert report['2048']['accuracy_change']['ci95']==[0.,0.]
    assert report['1024']['tokens'] <= report['1536']['tokens'] <= report['2048']['tokens']
    assert report['1024']['completed_correct'] <= report['1536']['completed_correct'] <= report['2048']['completed_correct']
    payload = dict(questions=n,samples=n*16,samples_per_question=16,draws=10_000,seed=20261215,strategies=report,
                   source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                   cohort_sha256=hashlib.sha256((out/'cohort.json').read_bytes()).hexdigest())
    (out/'midpoint-screen.json').write_text(json.dumps(payload,indent=2)+'\n')
    lines=['# Offline screen of a 1,536-token direct-answer budget','',
           f'The screen uses the {n} development questions excluded from the new live study. The archived long-generation run '
           f'has 16 direct answers per question ({16*n:,} samples). A midpoint of 1,536 tokens lies halfway between the two live limits. '
           'Each archived generation is evaluated at all three limits.', '',
           '| Token cap | Completed correct / samples | Mean tokens | Accuracy change vs. 2,048 (points) | Target tokens saved (%) | Correct per token change (%) |',
           '|---:|---:|---:|---:|---:|---:|']
    def fmt(x):
        return f'{100*x["value"]:+.1f} [{100*x["ci95"][0]:+.1f}, {100*x["ci95"][1]:+.1f}]'
    for cap,r in report.items():
        lines.append(f'| {cap} | {r["completed_correct"]:,}/{n*16:,} | {r["mean_tokens"]:.1f} | {fmt(r["accuracy_change"])} | '
                     f'{fmt(r["tokens_saved"])} | {fmt(r["relative_correct_per_token"])} |')
    lines += ['', 'The 95% intervals resample questions and keep all 16 generations paired. A correct answer counts when the archived sample '
              'reached end of sequence within the cap. The files retain final answers and token lengths, so an earlier usable boxed answer '
              'in an unfinished response cannot be recovered. Tokens count up to each cap. Timely accuracy, GPU costs, interference and '
              'short final requests require live serving measurements.', '',
              '[Historical cap-check protocol](../../../tcr_pipeline_full/tcr_pipeline/tcr_results/main/report/nothink_cap_report.md) · '
              '[Machine-readable estimates](midpoint-screen.json) · [Reproduce on CPU](screen_midpoint.py) · [Live comparison](README.md)']
    (out/'MIDPOINT.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines[6:9]))


if __name__=='__main__':
    main()
