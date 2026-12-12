"""Recheck the 100 target grades and stage charges and summarize changes in paired answers."""
import hashlib
import json
import math
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[2] / 'tcr_pipeline_full/tcr_pipeline'))
from answer_scoring import is_correct


def read(path):
    return json.loads(path.read_text())


def main():
    import math_verify  # Require the serving grader for the independent check.

    result = read(OUT/'result.json')
    if result['status'] != 'complete':
        return
    raw = Path(result['raw_root'])
    gold = read(raw/'input-bundle/cohort/gold.json')
    scored = [json.loads(line) for line in (OUT/'scored.jsonl').read_text().splitlines()]
    indexed = {(r['question'], r['policy'] or '1:0'): r for r in scored}
    block = raw/'attempt-1/runs/seed-20261210/seed-20261210-square'
    short = 'fixed-early-final'
    triggers = set()
    pairs = {}
    inputs = {}
    for cell in read(block/'cells.json'):
        if cell['control']:
            continue
        name = cell.get('policy') or '1:0'
        path = block / (cell['cell'] + '.jsonl')
        inputs[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        for r in map(json.loads, path.read_text().splitlines()):
            if r['stream'] != 'target' or not r['measured']:
                continue
            q = r['question_id']
            row = indexed.pop((q, name))
            charged = sum(stage.get('response', {}).get('usage', {}).get('completion_tokens', 0)
                          for part in r.get('parts', []) for stage in part['stages'])
            if charged != row['tokens'] or row['job'] != 1 or r['phase'] != row['phase']:
                raise ValueError(f'Denominator, phase or charged output mismatch for {q}')
            correct = int(r['status'] == 'completed' and r.get('pred') is not None and is_correct(gold[q], r['pred']))
            timely = bool(correct and r['latency_s'] <= result['loose_latency_s'])
            if correct != row['correct'] or timely != bool(row['correct_loose']):
                raise ValueError(f'Independent grade disagrees for {q}')
            if any(part.get('final_requested', False) for part in r.get('parts', [])):
                if name != short:
                    raise ValueError('Unexpected final stage in standard cheap')
                triggers.add(q)
            pairs.setdefault(q, {})[name] = row
    if indexed or len(pairs) != 50 or any(set(p) != {short, '1:0'} for p in pairs.values()):
        raise ValueError('Missing or duplicate paired targets')
    for name, c in result['conditions'].items():
        records = [p[name] for p in pairs.values()]
        timely = sum(r['correct_loose'] for r in records)
        efficiency = timely / sum(r['gpu_s'] for r in records)
        if timely != c['timely'] or sum(r['tokens'] for r in records) != c['tokens'] or not math.isclose(efficiency, c['efficiency']):
            raise ValueError(f'Independent totals disagree for {name}')
    both = sum(p['1:0']['correct_loose'] and p[short]['correct_loose'] for p in pairs.values())
    standard_only = result['conditions']['1:0']['timely'] - both
    early_only = result['conditions'][short]['timely'] - both
    standard_tokens = result['conditions']['1:0']['tokens']
    tail_tokens = sum(max(0, p['1:0']['tokens'] - 1024) for p in pairs.values())
    details = dict(questions=len(pairs), independent_symbolic_grades=len(scored), raw_stage_token_checks=len(scored),
                   trace_sha256=inputs, both=both, standard_only=standard_only, early_only=early_only,
                   neither=len(pairs)-both-standard_only-early_only, second_stages=len(triggers),
                   second_stage_timely=sum(pairs[q][short]['correct_loose'] for q in triggers),
                   standard_at_least_1024=sum(p['1:0']['tokens'] >= 1024 for p in pairs.values()),
                   standard_tail_tokens=tail_tokens, standard_tail_fraction=tail_tokens / standard_tokens)
    (OUT/'paired-answers.json').write_text(json.dumps(details, indent=2)+'\n')
    report = OUT/'README.md'
    base = report.read_text().split('\n## Paired answers\n', 1)[0].rstrip()
    report.write_text(base+'\n\n## Paired answers\n\n'
          +f'Both strategies answered {both}/50 questions correctly on time. Standard cheap alone answered {standard_only}, '
          +f'and early final alone answered {early_only}. The early-final strategy requested a second stage on {len(triggers)} targets, '
          +f'of which {details["second_stage_timely"]} finished correctly on time. In the standard cell, {details["standard_at_least_1024"]}/50 '
          +f'outputs reached 1,024 tokens. Tokens beyond this point accounted for {details["standard_tail_fraction"]:.1%} of the total. '
          +'All 100 symbolic grades and output-token charges were independently checked against the raw stages. '
          +'[Paired counts and checks](paired-answers.json) · [Analysis source](paired_confirmation.py)\n')
    print(json.dumps({k:v for k,v in details.items() if k != 'trace_sha256'}))


if __name__ == '__main__':
    main()
