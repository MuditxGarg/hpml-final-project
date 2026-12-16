# Interpretation: request limit 64 / 128 / 256 (A100, changing load, seeds 20261901-03)

**The binding server limit did not detectably change the headroom, and `kv-switch` does not pass in any arm.**

Headroom is the per-load-level hindsight best fixed action minus the best single fixed action, which was (1,0) in all three arms. Correct within the loose target (19.15 s), 150 questions, 3 seeds, 1,800 jobs per arm (4 entries).

| Request limit | (1,0) | (4,0) | (1,2048) | kv-switch | hindsight | headroom | kv-switch minus (1,0) |
|---|---|---|---|---|---|---|---|
| 64 | 0.633 | 0.549 | 0.378 | 0.656 | 0.678 | +0.044 [+0.022, +0.067] | +0.022 [-0.024, +0.073] |
| 128 | 0.678 | 0.671 | 0.458 | 0.713 | 0.733 | +0.056 [+0.027, +0.087] | +0.036 [-0.004, +0.078] |
| 256 | 0.711 | 0.644 | 0.482 | 0.702 | 0.744 | +0.033 [-0.002, +0.069] | -0.009 [-0.056, +0.038] |

**Manipulation check: passed.**

| Request limit | preemptions, control / (1,0) / (4,0) / (1,2048) | waiting share, control / (1,0) | max KV use | max running |
|---|---|---|---|---|
| 64 | 0 / 0 / 0 / 0 | 0.296 / 0.390 | 0.89 | 64 |
| 128 | 144 / 911 / 6542 / 6545 | 0.002 / 0.013 | 1.00 | 128 |
| 256 | 138 / 969 / 10960 / 7731 | 0.002 / 0.016 | 1.00 | 231 |

At 64 only the request limit is reached. At 256 only KV memory is. At 128, KV fills and the width and depth cells also reach the request limit.

**Predictions**
- Headroom at 64 not larger than at 128: difference 64 minus 128 is -0.011 [-0.042, +0.018]. Not contradicted, not shown either.
- `kv-switch` picks depth more often in contended phases at 64: **failed**. Contended depth share 0.080 (64), 0.076 (128), 0.080 (256).

**Other measures (kv-switch against (1,0))**

| Request limit | within tight target (9.57 s) | correct per GPU-s, loose | background within tight |
|---|---|---|---|
| 64 | 0.211 vs 0.496 | 2.85 vs 4.59 | 0.395 vs 0.454 |
| 128 | 0.384 vs 0.651 | 3.18 vs 5.12 | 0.577 vs 0.606 |
| 256 | 0.396 vs 0.660 | 3.14 vs 5.38 | 0.571 vs 0.636 |

(1,0) is better than `kv-switch` on the tight target and per GPU-second in every arm (all six intervals exclude zero), and leaves more background requests on time. At 256 the hindsight composite is also 0.238 below (1,0) on the tight target, because it takes depth in the light phases.

**Against the 12-02 run** (same setting as the 128 arm, 5 other seeds): headroom was +0.020 [+0.005, +0.036] then and is +0.056 now. Headroom above zero reproduced; its size did not. That spread between runs is larger than the 64 to 128 difference. The runs are not pooled.

**Limits**
- Rates and latency targets were calibrated at 128. At 64 the background alone waits about 30% of the time and its share within the tight target falls from 0.84 to 0.63, so the limit changes the effective load as well as which limit binds.
- The hindsight actions are chosen after seeing outcomes and the bootstrap holds that choice fixed, so the headroom intervals leave out selection uncertainty.
- Three seeds, one GPU type, one VM.

**Deviations**
- Two spot preemptions, 03:43 EST (limit 128, seed 20261901) and 09:38 EST (limit 64, seed 20261903). Each dropped one partial cell, which was rerun; those two blocks span two server sessions.
- The analysis script was written after the run finished but before any of it was scored; it reproduces the 12-02 headroom of +0.020.

## Reading the generated report
- `README.md` lists `hindsight-per-phase` among the per-job policies. It is not a policy and did not run: it is the offline composite described above.
- The commit shown in `README.md` is the checkout that assembled the blocks. Every cell ran at commit `5fd8772`.
- Each arm's recorded server command confirms its `--max-num-seqs` value and the pinned KV size.

## Reproducing the tables above
`evidence/analysis.json` holds the output of `analyze.py`, run on the three assembled and scored arms:

```bash
python analyze.py 64=<arm-64> 128=<arm-128> 256=<arm-256>
```

Each arm directory is made by `15_matched_real_answers.py assemble` from the three seed blocks of that limit, then `score`. Waiting share and maximum running requests come from the per-second server samples in the run directories, which are not committed.
