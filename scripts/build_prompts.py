"""Build the prompt file the harness replays: MATH-500 in question-id order, with the Qwen3 chat template applied.

Usage: python scripts/build_prompts.py OUTPUT.json
"""
import hashlib
import json
import sys
from pathlib import Path

MODEL = 'Qwen/Qwen3-1.7B'
REVISION = '70d244cc86ccca08cf5af4e1e306ecf908b1ad5e'
TEMPLATE = ('Solve the following math problem carefully. Think through the steps internally. '
            'After finishing your thinking, give ONLY the final answer formatted as '
            '\\boxed{ANSWER}, with no additional explanation in the final response.\n\n{problem}')
USED_SHA256 = '80bbfd16d10071e24a5fd537f24fdb1fd2d71d78e24259937e6d92f87a2f7995'


def main():
    from datasets import load_dataset
    from transformers import AutoTokenizer
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    rows = sorted(load_dataset('HuggingFaceH4/MATH-500', split='test'), key=lambda r: str(r['unique_id']))
    prompts = []
    for row in rows:
        message = [{'role': 'user', 'content': TEMPLATE.replace('{problem}', row['problem'])}]
        render = lambda thinking: tokenizer.apply_chat_template(message, tokenize=False, add_generation_prompt=True, enable_thinking=thinking)
        prompts.append(dict(id=str(row['unique_id']), thinking=render(True), nothinking=render(False)))
    out.write_text(json.dumps(prompts))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f'{len(prompts)} prompts -> {out}')
    print('matches the file used for the reported runs' if digest == USED_SHA256 else f'WARNING: differs from the file used for the reported runs ({digest})')


if __name__ == '__main__':
    main()
