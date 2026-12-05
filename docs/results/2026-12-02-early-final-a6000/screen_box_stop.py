"""Estimate the output left after the first usable boxed answer in the development traces."""
import hashlib
import json
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
DEV = OUT.parent / '2026-12-02-dynamic-load-pilot-a6000'
sys.path.insert(0, str(OUT.parents[2] / 'tcr_pipeline_full/tcr_pipeline'))
from answer_scoring import is_correct, last_boxed, norm_key
from matched_real_answers import load_tokenizer


def first_answer(text, tokenizer):
    tokens = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
    offsets = tokens['offset_mapping']
    previous = 0
    for count, (_, end) in enumerate(offsets, start=1):
        if end > previous and '}' in text[previous:end]:
            value = last_boxed(text[:end])
            if norm_key(value) is not None:
                return value, len(offsets) - count, len(offsets)
        previous = max(previous, end)
    return None, 0, len(offsets)


def main():
    import math_verify  # Require the same symbolic scorer as the serving report.

    raw = Path(json.loads((DEV / 'sources.json').read_text())['raw_root'])
    block = raw / 'matched/seed-20261202-step'
    path = block / 'cell-0-N1-B0.jsonl'
    gold = json.loads((raw / 'cohort/gold.json').read_text())
    baseline = {r['question']: r for r in map(json.loads, (DEV / 'scored.jsonl').read_text().splitlines())
                if r['policy'] is None and r['n'] == 1 and r['budget'] == 0}
    tokenizer = load_tokenizer()
    jobs = []
    for r in map(json.loads, path.read_text().splitlines()):
        if r['stream'] != 'target' or not r['measured']:
            continue
        q = r['question_id']
        if r['status'] not in ('completed', 'no_answer') or len(r['parts']) != 1:
            raise ValueError('Expected the fifty delivered, single-sample development targets')
        choice = r['parts'][0]['stages'][0]['response']['choices'][0]
        first, saved, retokenized = first_answer(choice['text'], tokenizer)
        last = last_boxed(choice['text'])
        original_correct = last is not None and is_correct(gold[q], last)
        if int(original_correct) != baseline[q]['correct']:
            raise ValueError('Recomputed development grade disagrees with the recorded result')
        jobs.append(dict(question=q, billed=r['completion_tokens'], retokenized=retokenized,
                         has_early_box=first is not None, trailing_tokens=saved,
                         answer_changed=norm_key(first) != norm_key(last), original_correct=bool(original_correct),
                         first_correct=first is not None and bool(is_correct(gold[q], first))))
    if len(jobs) != 50 or {r['question'] for r in jobs} != set(baseline):
        raise ValueError('The complete development cohort is required')
    total = lambda field: sum(r[field] for r in jobs)
    answer = dict(
        study='Exploratory CPU screen selected after the two early-final pilot blocks. Only the earlier development cohort was used.',
        cohort=50, billed_tokens=total('billed'), retokenized_tokens=total('retokenized'), parsed_first_box=total('has_early_box'),
        trailing_tokens=total('trailing_tokens'), trailing_fraction=total('trailing_tokens')/total('retokenized'),
        answers_changed=total('answer_changed'), original_correct=total('original_correct'), first_correct=total('first_correct'),
        gains=sum(r['first_correct'] and not r['original_correct'] for r in jobs),
        losses=sum(r['original_correct'] and not r['first_correct'] for r in jobs),
        trace_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        scorer='The project symbolic grader, verified against the recorded unmodified answers.',
        limitation='Original output token IDs were pruned. Offsets come from re-tokenizing the returned text with the pinned model tokenizer. '
                   'The calculation describes token tails and answer changes. Latency, queue effects and interruption overhead require live serving.',
        rows=jobs)
    (OUT/'development-box-stop.json').write_text(json.dumps(answer, indent=2)+'\n')
    print(json.dumps({k:v for k,v in answer.items() if k not in ('rows','study','scorer','limitation','trace_sha256')}))


if __name__ == '__main__':
    main()
