"""Fluid model of KV-cache usage and decode speed, fitted on background-only calibration and tested on matched cells.

A decode step of the server takes tau seconds and advances every running sequence by one token. The model is

    tau = a + k * K          K = resident KV tokens (the "kv" form)
    tau = a + k * R          R = running sequences  (the "seq" form)

By Little's law, a sequence with prompt P and output L stays resident for L * tau seconds and holds on average
P + L/2 tokens, so with offered demands over the scheduled duration T

    G = sum(L) / T                  tokens per second
    W = sum(P * L + L^2 / 2) / T    token-squared per second

the means are R = G * tau and K = W * tau. Solving gives tau = a / (1 - k * W) for the kv form (G for the seq form),
and a predicted KV usage of W * tau / C, where C is the KV capacity in tokens. Where the denominator is not positive,
the model predicts that the cache cannot hold the offered load.

The L^2/2 term is why long sequences fill the cache faster per generated token than short ones: depth (one long
sequence) and width (several short ones) with the same total tokens load the cache differently.

`fit` uses only the stable rungs of sustained calibrations (background-only traffic); `predict` takes matched run
directories. Nothing is fitted on the matched cells. See docs/kv-fluid-model.md.
"""
import argparse
import json
import math
from pathlib import Path

FORMS = ('kv', 'seq')


def calibration_points(calibrations, capacity):
    """(running mean, resident KV tokens, step time) of every stable calibration rung; step time = running / tokens per s."""
    points = []
    for path in calibrations:
        for rung in json.loads((Path(path) / 'calibration.json').read_text())['rungs']:
            queue = rung.get('queue') or {}
            if rung.get('stable') and queue.get('tokens_per_s') and queue.get('running_mean') is not None:
                points.append(dict(source=str(path), rung=rung['rung'], running=queue['running_mean'],
                                   kv_tokens=queue['kv_cache_mean'] * capacity, tau_s=queue['running_mean'] / queue['tokens_per_s']))
    return points


def fit(points, form):
    """Least-squares a, k of tau = a + k * x, with x the KV tokens (kv) or running sequences (seq)."""
    xs = [p['kv_tokens'] if form == 'kv' else p['running'] for p in points]
    ys = [p['tau_s'] for p in points]
    if len(points) < 2 or max(xs) == min(xs):
        raise ValueError('need at least two calibration rungs with different load')
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    k = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    a = my - k * mx
    residuals = [y - (a + k * x) for x, y in zip(xs, ys)]
    return dict(form=form, a=a, k=k, rungs=len(points), rms_s=math.sqrt(sum(r * r for r in residuals) / len(residuals)))


def predict_demand(G, W, model, capacity):
    """Predicted step time and KV usage for offered demands G (tokens/s) and W (token^2/s). None when not sustainable."""
    load = model['k'] * (W if model['form'] == 'kv' else G)
    if load >= 1:
        return dict(tau_s=None, kv_usage=None, sustainable=False)
    tau = model['a'] / (1 - load)
    return dict(tau_s=tau, kv_usage=W * tau / capacity, sustainable=True)


def sequences(row, background_prompt_tokens):
    """(prompt, output) tokens of every sequence a request row sent: one per background request, one per stage of each target sample."""
    if row['stream'] == 'background':
        return [(background_prompt_tokens, row['completion_tokens'])] if row.get('completion_tokens') else []
    found = []
    for part in row.get('parts') or []:
        for stage in part.get('stages', []):
            usage = (stage.get('response') or {}).get('usage') or {}
            if usage.get('completion_tokens'):
                found.append((usage.get('prompt_tokens', 0), usage['completion_tokens']))
    return found


def cell_demand(rows, prompt_tokens_total, duration_s):
    """Offered G and W of one cell over its scheduled duration.

    Background prompt lengths are not stored per request; their mean is the server's prompt-token count for the
    cell minus the target prompts, divided by the background requests.
    """
    target = [s for r in rows if r['stream'] == 'target' for s in sequences(r, 0)]
    background = [r for r in rows if r['stream'] == 'background' and r.get('completion_tokens')]
    prompt = max(prompt_tokens_total - sum(p for p, _ in target), 0) / len(background) if background else 0.
    seqs = target + [s for r in background for s in sequences(r, prompt)]
    return dict(G=sum(l for _, l in seqs) / duration_s, W=sum(p * l + l * l / 2 for p, l in seqs) / duration_s,
                sequences=len(seqs), background_prompt_tokens=prompt)


def matched_cells(run):
    """Every completed constant-rate cell of a matched run, with its offered demand and what the server measured."""
    run = Path(run)
    manifest = json.loads((run / 'manifest.json').read_text())
    duration = manifest['window_s'] + (manifest.get('configuration') or {}).get('warmup', 0)
    for block in manifest['completed']:
        for cell in json.loads((run / block / 'cells.json').read_text()):
            if cell.get('schedule'):
                continue  # the demand of a schedule changes within the cell; this model is for constant rates
            rows = [json.loads(line) for line in (run / block / f'{cell["cell"]}.jsonl').read_text().splitlines()]
            server = cell['server']
            yield dict(run=run.name, block=block, cell=cell['cell'], seed=cell['seed'], rate=cell['rate_label'],
                       n=cell['n'], budget=cell['budget'], policy=cell.get('policy'), control=cell['control'],
                       **cell_demand(rows, server['counters']['prompt_tokens'], duration),
                       kv_mean=server['kv_cache']['mean'], kv_max=server['kv_cache']['max'],
                       preemptions=server['counters']['preemptions'], waiting_max=server['waiting']['max'],
                       background_p95_s=cell['streams']['background']['latency_s']['p95'])


def auc(scores, labels):
    """Probability that a positive cell scores above a negative one (ties count half). None without both classes."""
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return None
    return sum((p > q) + .5 * (p == q) for p in pos for q in neg) / (len(pos) * len(neg))


def evaluate(cells, model, capacity, late_s):
    """Prediction errors and separation of preempted and late cells. Unsustainable predictions rank above every other."""
    rows = []
    for cell in cells:
        p = predict_demand(cell['G'], cell['W'], model, capacity)
        rows.append(dict(cell, predicted_kv_usage=p['kv_usage'], predicted_tau_s=p['tau_s'], sustainable=p['sustainable']))
    finite = [r for r in rows if r['sustainable']]
    errors = [r['predicted_kv_usage'] - r['kv_mean'] for r in finite]
    score = [r['predicted_kv_usage'] if r['sustainable'] else math.inf for r in rows]
    bands = []
    for low, high in ((0, .4), (.4, .6), (.6, .7), (.7, .8), (.8, math.inf)):
        inside = [r for r, s in zip(rows, score) if low <= s < high]
        bands.append(dict(predicted_from=low, predicted_to=None if high == math.inf else high, cells=len(inside),
                          measured_kv_mean=sum(r['kv_mean'] for r in inside) / len(inside) if inside else None,
                          preempted=sum(r['preemptions'] > 0 for r in inside), late_background=sum(r['background_p95_s'] > late_s for r in inside)))
    return dict(model=model, cells=len(rows), sustainable=len(finite),
                kv_mean_mae=sum(abs(e) for e in errors) / len(errors) if errors else None,
                kv_mean_bias=sum(errors) / len(errors) if errors else None,
                auc_preempted=auc(score, [r['preemptions'] > 0 for r in rows]),
                auc_late_background=auc(score, [r['background_p95_s'] > late_s for r in rows]),
                bands=bands, rows=rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--calibration', nargs='+', required=True, help='sustained calibration directories (fit)')
    p.add_argument('--matched', nargs='+', required=True, help='matched run directories (test); never assembled copies of the same blocks')
    p.add_argument('--capacity-tokens', type=float, required=True, help='KV cache size of the server, in tokens')
    p.add_argument('--late-s', type=float, required=True, help='background p95 above this counts as late (the loose target)')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    points = calibration_points(args.calibration, args.capacity_tokens)
    cells = [c for run in args.matched for c in matched_cells(run)]
    results = [evaluate(cells, fit(points, form), args.capacity_tokens, args.late_s) for form in FORMS]
    (out / 'cells.jsonl').write_text(''.join(json.dumps(dict(r, form=res['model']['form'])) + '\n' for res in results for r in res['rows']))
    (out / 'summary.json').write_text(json.dumps(dict(
        arguments=vars(args), calibration_points=points,
        results=[{k: v for k, v in res.items() if k != 'rows'} for res in results],
        definitions=dict(fit='least squares on stable background-only calibration rungs only; matched cells are never used to fit',
                         demand='G and W from the request rows of each cell over its scheduled duration (window plus warm-up)',
                         auc='predicted KV usage as a score for preempted cells and for cells whose background p95 exceeds --late-s; an unsustainable prediction ranks highest')),
        indent=2) + '\n')
    for res in results:
        m = res['model']
        print(f"{m['form']}: a={m['a']:.5f}s k={m['k']:.3e} on {m['rungs']} rungs; KV MAE {res['kv_mean_mae']:.3f} bias {res['kv_mean_bias']:+.3f}; "
              f"AUC preempted {res['auc_preempted']:.3f} late {res['auc_late_background']:.3f} over {res['cells']} cells")
    print(out / 'summary.json')


if __name__ == '__main__':
    main()
