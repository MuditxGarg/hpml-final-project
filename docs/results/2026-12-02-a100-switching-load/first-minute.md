# The first minute after A100 load rose

Of 375 contended targets per arm, 110 were offered in the first minute and 265 in the remaining 145 seconds. In the switch cells, the reconstructed 60-second KV mean was below the depth cutoff at **29 or 30 of the first 110 offers** and **zero of the later 265**, depending on how the integer-second samples were aligned. This locates the offers where the archived signal favored depth. Verifying the action each request received requires its decision record. [CPU reconstruction](first-minute.json) · [Run and source tables](README.md)

| Serving seed | First reconstructed mean at or above cutoff, seconds after load rose | Offers before that crossing | Below cutoff in first minute, previous bin | Below cutoff in first minute, including offer bin |
|---:|---:|---:|---:|---:|
| 20261801 | 18 | 7 | 7 | 7 |
| 20261802 | 19 | 7 | 7 | 7 |
| 20261803 | 12 | 4 | 5 | 4 |
| 20261804 | 8 | 3 | 3 | 3 |
| 20261805 | 22 | 8 | 8 | 8 |

The change occurred at cell second 265. Each seed had 22 scheduled targets in `[265, 325)` and 53 in the rest of contention. The original matched runner placed target offers at the centers of equal intervals and shuffled the 150 questions by serving seed. W&B recorded the latest successful KV reading in each integer-second bin. One reconstruction uses the most recent bin that ended before the scheduled offer. The other includes the offer's own bin, whose sample could have arrived after that offer. Both apply the frozen 0.4838 cutoff and five-second freshness limit. The original policy reads the signal at dispatch. [Analysis code](../../../cluster/a100_transition_requests.py) · [Archived cell telemetry](evidence.zip)

A separate CPU check in Slurm job `14392334` used the trace generator, signal reader and policy from the recorded serving commit `976a191`. It reproduced all 750 scheduled target positions and both telemetry counts in every seed and window.

## What the grades establish

The switch delivered 244 timely correct answers under contention and direct answering delivered 258. The difference of 14 comprises **three fewer eventual correct answers** (258 versus 261) and **eleven more correct answers that arrived late** (14 versus 3). The phase totals allow anywhere from 0 to 14 of the switch's late correct answers, and 0 to 3 of direct's, to have fallen in the first minute. The available grades therefore leave the timing of those losses unresolved. [Published counts](analysis.json)

On December 13, 2026, all 32 W&B records in `a100-tv-20261202-matched` were checked. Their output artifacts comprised 32 metric histories and three aggregate tables. The GCP launcher's backup path for this run is `gs://<bucket>/runs/a100-tv-20261202/runs/a100-tv-20261202-matched/`. A readable copy of the scored rows or the original cell logs is needed to finish the paired analysis. [Public file inventory](wandb-file-inventory.json) · [GCP backup layout](../../cluster-runs.md#google-cloud-vms-a100-l4)

## Reproduce on CPU

```sh
dir=docs/results/2026-12-02-a100-switching-load
python cluster/a100_transition_requests.py --output /tmp/a100-first-minute.json
cmp /tmp/a100-first-minute.json "$dir/first-minute.json"
```

To compute observed outcomes, supply the original `scored.jsonl`, its gzip equivalent, or the matched run directory. Scored rows use the standard library. For a directory containing only raw cell logs, use the project environment with `math-verify==0.9.0` and the saved 150-question gold. The command pairs switch and direct offers by question and seed, including failures, and checks the resulting grades against every published seed and phase total. Output includes the late-correct and timely-correct differences per offered pair and how often direct alone was timely when the switch chose depth. [Pinned grading environment](../../../cluster/requirements-offline.lock)

```sh
python cluster/a100_transition_requests.py --requests "$A100_REQUESTS" --output /tmp/a100-observed-pairs.json
```

Slurm job `14392327` reproduced the published JSON byte for byte, exercised the pinned symbolic grader on CPU and passed all 240 repository tests.
