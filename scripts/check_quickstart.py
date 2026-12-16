"""Print the recomputed comparison and fail unless it equals the committed one (run directory names aside)."""
import json
import sys

committed, recomputed = (json.load(open(path)) for path in sys.argv[1:3])
# Compare the fields the committed table has; later versions of the harness add mean GPU power.
keys = set(committed['entries'][0]) - {'run'}
strip = lambda entries: [{k: e[k] for k in keys} for e in entries]
print(f"{'load':10} {'entry':16} {'correct within loose':>21} {'per GPU-s':>10}")
for e in recomputed['entries']:
    print(f"{e['rate']:10} {e['entry']:16} {e['correct_within_loose']:21.3f} {e['correct_within_loose_per_gpu_s']:10.3f}")
same = strip(committed['entries']) == strip(recomputed['entries']) and committed['paired_differences'] == recomputed['paired_differences']
print(f"\n{len(recomputed['paired_differences'])} paired differences with 95% intervals: {'MATCH' if same else 'DIFFER from'} the committed table")
sys.exit(0 if same else 1)
