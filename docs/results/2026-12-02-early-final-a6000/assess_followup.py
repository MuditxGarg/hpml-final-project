"""Assess a cap-only comparator from recorded prefixes and estimate precision for a future quality study."""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys

OUT = Path(__file__).resolve().parent
CONFIRM = OUT.parent / '2026-12-02-early-final-confirmation-a6000'
sys.path.insert(0, str(OUT.parents[2] / 'tcr_pipeline_full/tcr_pipeline'))
from answer_scoring import last_boxed, norm_key


def read(path):
    return json.loads(path.read_text())


def examine(doc, root):
    rows = [json.loads(line) for line in (doc/'scored.jsonl').read_text().splitlines()]
    fixed = {(r['seed'], r['question']): r for r in rows if r['policy'] == 'fixed-early-final'}
    standard = {(r['seed'], r['question']): r for r in rows if r['policy'] is None and r['n'] == 1 and r['budget'] == 0}
    if fixed.keys() != standard.keys():
        raise ValueError('Both fixed conditions must cover every question and serving seed')
    traces, visited = {}, set()
    calls = successful = final_tokens = 0
    for manifest in sorted((root/'attempt-1/runs').glob('*/manifest.json')):
        for name in read(manifest)['completed']:
            block = manifest.parent / name
            cell, = [c for c in read(block/'cells.json') if c.get('policy') == 'fixed-early-final']
            path = block / (cell['cell']+'.jsonl')
            traces[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
            for job in map(json.loads, path.read_text().splitlines()):
                if job['stream'] != 'target' or not job['measured']:
                    continue
                key = cell['seed'], job['question_id']
                if key in visited:
                    raise ValueError('Duplicate target')
                visited.add(key)
                part, = job['parts']
                stages = part['stages']
                charges = [s['response']['usage']['completion_tokens'] for s in stages]
                if sum(charges) != fixed[key]['tokens']:
                    raise ValueError('Recorded stage charges differ from the score')
                if not part.get('final_requested'):
                    if len(stages) != 1:
                        raise ValueError('Unexpected stage without a final request')
                    continue
                first = stages[0]['response']['choices'][0]
                if (len(stages) != 2 or stages[1]['stage'] != 'final' or charges[0] != 1024
                        or first['finish_reason'] != 'length' or norm_key(last_boxed(first['text'])) is not None):
                    raise ValueError('A triggered prefix does not satisfy the original stopping rule')
                calls += 1
                final_tokens += charges[1]
                successful += fixed[key]['correct_loose']
    if visited != fixed.keys():
        raise ValueError('Unaccounted fixed early-final target')
    differences = defaultdict(list)
    for key, f in fixed.items():
        differences[key[1]].append(f['correct_loose'] - standard[key]['correct_loose'])
    qdiff = [statistics.mean(v) for v in differences.values()]
    sd = statistics.stdev(qdiff)
    z = statistics.NormalDist().inv_cdf(.975) + statistics.NormalDist().inv_cdf(.80)
    total_tokens = sum(r['tokens'] for r in fixed.values())
    total_timely = sum(r['correct_loose'] for r in fixed.values())
    return dict(questions=len(qdiff), serving_seeds=sorted({s for s, _ in fixed}), target_requests=len(fixed),
                fixed_early_timely=total_timely, fixed_early_tokens=total_tokens,
                final_calls=calls, final_tokens=final_tokens, timely_from_final=successful,
                cap_only_timely_on_recorded_prefixes=total_timely-successful, cap_only_tokens=total_tokens-final_tokens,
                paired_difference_sd=sd, observed_quality_difference=statistics.mean(qdiff),
                approximate_questions_if_true_gap_is_zero=math.ceil((z*sd/.05)**2),
                approximate_questions_if_true_gap_is_minus_two_points=math.ceil((z*sd/.03)**2),
                scored_sha256=hashlib.sha256((doc/'scored.jsonl').read_bytes()).hexdigest(),
                trace_sha256=traces)


def main():
    pilot = examine(OUT, Path(read(OUT/'sources.json')['raw_root']))
    check = examine(CONFIRM, Path(read(CONFIRM/'result.json')['raw_root']))
    data = dict(pilot=pilot, independent_check=check,
                stage_method='Remove only second-stage generations from recorded fixed early-final responses. Every triggered first-stage prefix ends at 1024 billed tokens and has no usable box. Keep non-triggered traces and timings fixed. This does not simulate a changed server.',
                size_method='For each question average the fixed early-final minus standard binary timely grades across its serving repeats. Use its sample standard deviation s in ceil(((z(.975)+z(.80))*s/(true_gap+.05))^2). Estimate each cohort separately. This approximates 80% power for the quality guard alone under a normal approximation.')
    (OUT/'follow-up-evidence.json').write_text(json.dumps(data, indent=2)+'\n')
    print(json.dumps({k:{f:v for f,v in d.items() if 'sha256' not in f} for k,d in [('pilot',pilot),('confirmation',check)]}))


if __name__ == '__main__':
    main()
