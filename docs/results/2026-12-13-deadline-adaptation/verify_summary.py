"""Recompute the published timely-correct table from preserved scored rows."""
import csv
from pathlib import Path
from collections import defaultdict
root = Path(__file__).resolve().parent
expected = {
    'pressure-qualified-20261213/targets.csv': {'fixed-direct': (180,132,132), 'fixed-reasoning': (180,109,139), 'known-load': (180,139,139), 'matched-random': (180,128,137)},
    'targets.csv': {'fixed-direct': (120,80,80), 'fixed-reasoning': (120,78,96), 'known-load': (120,90,90), 'realtime-quota': (120,85,85), 'matched-random': (120,80,86)},
}
for file, wanted in expected.items():
    counts=defaultdict(lambda:[0,0,0]); seen=set()
    with (root/'evidence'/file).open() as stream:
        for row in csv.DictReader(stream):
            key=(row['condition'],row['question'])
            assert key not in seen, key
            seen.add(key)
            assert row['status'] in {'completed', 'no_answer'}, row
            c=counts[row['condition']]; c[0]+=1
            c[1]+=row['correct_30s']=='True'; c[2]+=row['correct_87s']=='True'
    actual={k:tuple(v) for k,v in counts.items()}
    assert actual==wanted, (file,actual,wanted)
    print(file, actual)
print('PASS: published counts match scored request evidence; no duplicate question/policy rows.')
