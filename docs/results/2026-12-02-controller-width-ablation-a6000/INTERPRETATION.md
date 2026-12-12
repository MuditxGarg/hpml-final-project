# Removing width improves the controller, but cheap inference still wins

The approved study finished **one of three planned serving seeds**, covering 75 distinct questions, eight conditions and 525 target decisions. Removing the width action improved efficiency over the original controller and eliminated its observed preemptions. It did **not** establish the project's primary claim of beating cheap inference on correct on-time answers per attributed GPU-second.

| Condition | Correct on time / 75 | Correct on time / attributed GPU-s | Measurement-window preemptions | Worst phase background p95 |
|---|---:|---:|---:|---:|
| Cheap `(1,0)` | 55 | 2.887 | 0 | 16.698 s |
| Original controller | 51 | 1.015 | 48 | 19.458 s |
| Two-action controller | 50 | 1.555 | 0 | 18.375 s |
| New load-blind mixture | 48 | 1.424 | 0 | 18.035 s |

The primary paired difference, new controller minus cheap, was **−1.332 correct on-time answers per attributed GPU-second**, with a 95% interval of **[−2.012, −0.804]**. Against the original controller, the difference was **+0.540 [0.249, 0.841]**, a 53% point improvement. The latter is a secondary, pointwise comparison. All intervals use 2,000 paired question-bootstrap resamples; one serving seed leaves seed-to-seed variation unmeasured.

![Paired efficiency differences](figures/paired-efficiency.png)

Timely answer quality did not show a clear improvement over the original controller: 50 versus 51 correct answers, a fraction difference of −0.013 [−0.080, +0.053]. This interval does not establish noninferiority. The new controller's efficiency advantage over the new mixture was also inconclusive: +0.131 [−0.218, +0.492]. Their realized deep-action shares differed: 42/75 (56%) for the controller and 51/75 (68%) for the mixture. This comparison cannot isolate the value of reacting to load from the amount of computation used.

All **64 condition/phase background checks** met the frozen loose target of 27.554 seconds. Each condition completed all 1,156 measured background requests within that target. There were no target transport failures or power-state warnings. Missing final answers still occurred and count as failures: cheap had four, the original and new controllers two each, and the new mixture three. The [full tables](README.md) retain every condition and the tighter target in the machine-readable results.

The 53% improvement concerns **token-attributed target efficiency**. GPU attribution estimates a target's share of whole-cell wall time from generated tokens; it does not directly measure isolated target compute cost. Whole-cell goodput, including timely synthetic background requests, changed only from 2.654 to 2.668 completions/s between the old and new controllers; cheap reached 2.685. These are descriptive point estimates, not evidence of a 53% server-throughput gain.

The [transition plots](README.md#transition-diagnostics) show the original controller reaching near-full KV capacity and queueing, whereas the new controller had no waiting requests or preemptions. The original controller incurred 48 preemptions during measurement and another 63 during drain; the new controller had zero across the full trace. Full-trace counters and measurement-window counters are separated in [telemetry-windows.csv](telemetry-windows.csv). The intervention removed the width rule while retaining the 0.5 depth threshold, five-second freshness limit and cheap fallback. The policies were not retuned after seeing results.

## What ran and why only one seed completed

The 75-question cohort excludes the earlier 50-question A6000 development pilot. Questions were sampled proportionally by MATH level and frozen with the policies, seeds and analysis rules before evaluation. Earlier MATH-500 exploration still prevents calling this an untouched benchmark. Serving used the pinned Qwen3-1.7B revision on one RTX A6000 with BF16, vLLM 0.32.0, prefix caching and 55,664 KV tokens. Fresh calibration established light/contended rates of 2.128/3.952 requests/s and tight/loose targets of 13.777/27.554 seconds. Each condition used eight alternating 47.447-second measurement phases after 60 seconds of warm-up.

Slurm granted a **2h 15m backfill allocation** after documented host-memory and timing adjustments made while the job was pending. The executed bundle's only changes from the original bundle were deadline handling and provenance; policies, cohort, serving code and analysis rules were unchanged. After the first complete block, the next block plus the required timing margin needed 78.8 minutes with only 37.5 minutes remaining. The admission guard therefore skipped seeds 20261205 and 20261206. This was a planned resource fallback, not an outcome-based stopping decision or a failed comparison.

GPU job **14225420** completed successfully on December 2, 2026, from **02:06:23 to 03:41:58 EST**, using **5,735 allocation seconds (1h 35m 35s)** of the approved five-hour budget. CPU watchdog **14225419** finished successfully at 03:43:27 EST after collecting the results. There was one GPU attempt and no retry. Both allocations have ended. The earlier development pilot is outside this new allocation budget. See [final status](final-status.json), [accounting](slurm-accounting.txt) and the [pre-execution amendment](pre-execution-amendment.json).

The CPU suite passed **117 tests**. A separate CPU fake-server integration exercised all eight conditions and the collector; a symbolic-scoring smoke check used the production grader. The actual run passed **1,686 integrity checks**, including frozen-file hashes, cohort exclusion, matched arrivals, policy decision replay, scoring coverage and independent reproduction of efficiency totals. See [validation](validation.json) and [integrity audit](integrity-audit.json).

## Recommended next work

1. Replicate the same frozen comparison with all three seeds in one sufficiently long allocation and one fresh calibration. A 4.5-hour allocation allows room for the observed roughly one-hour blocks, setup, calibration and the admission margin. Keep this one-seed result separate if calibration changes.
2. Keep cheap inference as the efficiency baseline and the two-action controller as the simpler controller reference. Replication should precede additional threshold or hysteresis tuning. The current mixture comparison does not establish a load-awareness advantage.
3. For the next research change, test question-dependent incremental benefit, such as a prespecified cheap-first selective fallback. Validate actual mixture costs and freeze selection before evaluation. The [completed probe audit](../2026-12-02-probe-evaluation/README.md) found no reliable advantage with feasibility in every fold, so more learned-router complexity is not yet justified.

The [full numerical report](README.md), [overview figure](figures/condition-overview.pdf), [frozen protocol](protocol.json) and [source references](sources.json) preserve the evidence needed to reproduce or challenge these conclusions. Raw traces and the immutable executed bundle remain under `evaluation-results/controller-width-ablation-20261202T062010Z/`.
