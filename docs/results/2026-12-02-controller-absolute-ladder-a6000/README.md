# Controller width ablation on RTX A6000

3 of 3 planned seed blocks completed; 24 cells, 1575 target decisions, 75 distinct questions. Seeds repeat questions and are not independent question samples.

Primary difference, two-action controller minus cheap: **-1.223 (95% CI -1.896 to -0.723) correct on-time answers per attributed GPU-second**. The prespecified efficiency claim is not established by this study.

The new controller violated the loose background target in 0 of 24 seed/phase checks. Frozen latency targets: tight 13.144s, loose 26.288s. Fresh light/contended rates: 2.5000/4.5000 requests/s.

GPU seconds are estimated from generated-token share of whole-cell wall time. Background is synthetic; target answers are real and graded. Intervals resample paired questions with all seed replicates together. Secondary intervals are pointwise. The small number of serving seeds provides limited evidence about future seed variability.

## Pooled conditions

| Condition | Accuracy | Correct within loose | Correct within loose / attributed GPU-s | Whole-cell goodput / s | Preemptions in measurement window |
|---|---:|---:|---:|---:|---:|
| 1:0 | 0.698 | 0.693 | 3.216 | 3.032 | 237 |
| 1:2048 | 0.769 | 0.382 | 0.789 | 2.879 | 2228 |
| 4:0 | 0.747 | 0.693 | 0.903 | 2.911 | 3267 |
| kv-ladder | 0.711 | 0.627 | 1.281 | 2.982 | 1822 |
| mix-kv-ladder | 0.724 | 0.507 | 0.919 | 2.905 | 2139 |
| mix-two-action-kv | 0.724 | 0.533 | 1.307 | 2.930 | 1389 |
| two-action-kv | 0.729 | 0.640 | 1.993 | 3.015 | 896 |

## Secondary paired differences

| New controller minus | Correct within loose | Correct within loose / attributed GPU-s |
|---|---:|---:|
| 1:0 | -0.053 (95% CI -0.116 to +0.009) | -1.223 (95% CI -1.896 to -0.723) |
| 1:2048 | +0.258 (95% CI +0.187 to +0.329) | +1.204 (95% CI +0.902 to +1.553) |
| 4:0 | -0.053 (95% CI -0.124 to +0.013) | +1.089 (95% CI +0.804 to +1.406) |
| kv-ladder | +0.013 (95% CI -0.044 to +0.071) | +0.712 (95% CI +0.488 to +0.945) |
| mix-kv-ladder | +0.133 (95% CI +0.071 to +0.200) | +1.073 (95% CI +0.790 to +1.389) |
| mix-two-action-kv | +0.107 (95% CI +0.040 to +0.169) | +0.686 (95% CI +0.415 to +0.983) |

## Per-seed results

| Seed | Condition | Correct / jobs (loose) | Attributed efficiency | Background p95 (s) | Violating phases / 8 | Preemptions in measurement window |
|---|---|---:|---:|---:|---:|---:|
| 20261204 | 1:0 | 53/75 | 3.187 | 18.353 | 0 | 17 |
| 20261204 | kv-ladder | 49/75 | 1.260 | 22.031 | 0 | 667 |
| 20261204 | 4:0 | 49/75 | 0.841 | 23.560 | 1 | 1489 |
| 20261204 | 0:0 | 0/0 | — | 17.034 | 0 | 0 |
| 20261204 | 1:2048 | 27/75 | 0.751 | 22.366 | 0 | 673 |
| 20261204 | mix-kv-ladder | 40/75 | 0.998 | 21.053 | 0 | 556 |
| 20261204 | mix-two-action-kv | 42/75 | 1.458 | 19.597 | 0 | 294 |
| 20261204 | two-action-kv | 51/75 | 2.055 | 19.432 | 0 | 244 |
| 20261205 | 4:0 | 55/75 | 0.955 | 25.484 | 2 | 694 |
| 20261205 | 0:0 | 0/0 | — | 18.053 | 0 | 0 |
| 20261205 | 1:2048 | 29/75 | 0.792 | 22.721 | 0 | 814 |
| 20261205 | mix-two-action-kv | 38/75 | 1.225 | 21.454 | 0 | 438 |
| 20261205 | 1:0 | 50/75 | 3.172 | 19.726 | 0 | 165 |
| 20261205 | two-action-kv | 49/75 | 2.085 | 20.680 | 0 | 216 |
| 20261205 | kv-ladder | 46/75 | 1.322 | 23.070 | 1 | 462 |
| 20261205 | mix-kv-ladder | 34/75 | 0.839 | 22.739 | 0 | 795 |
| 20261206 | kv-ladder | 46/75 | 1.265 | 21.830 | 0 | 693 |
| 20261206 | mix-two-action-kv | 40/75 | 1.249 | 24.486 | 1 | 657 |
| 20261206 | mix-kv-ladder | 40/75 | 0.922 | 25.445 | 2 | 788 |
| 20261206 | two-action-kv | 44/75 | 1.837 | 21.637 | 0 | 436 |
| 20261206 | 1:2048 | 30/75 | 0.822 | 24.747 | 1 | 741 |
| 20261206 | 4:0 | 52/75 | 0.915 | 26.095 | 2 | 1084 |
| 20261206 | 1:0 | 53/75 | 3.289 | 19.413 | 0 | 55 |
| 20261206 | 0:0 | 0/0 | — | 17.953 | 0 | 0 |

## Actual policy shares and failures

- 1:0 status counts: {'completed': 207, 'no_answer': 18, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- 1:2048 status counts: {'completed': 224, 'no_answer': 1, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- 4:0 status counts: {'completed': 220, 'no_answer': 5, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- kv-ladder: {'1:0': 73, '1:2048': 81, '4:0': 71}; reasons: {'fallback': 73, 'rule 0': 81, 'rule 1': 71}.
- kv-ladder status counts: {'completed': 219, 'no_answer': 6, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- mix-kv-ladder: {'1:0': 13, '1:2048': 142, '4:0': 70}; reasons: {'mixture': 225}.
- mix-kv-ladder status counts: {'completed': 223, 'no_answer': 2, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- mix-two-action-kv: {'1:0': 61, '1:2048': 164}; reasons: {'mixture': 225}.
- mix-two-action-kv status counts: {'completed': 219, 'no_answer': 6, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- two-action-kv: {'1:0': 133, '1:2048': 92}; reasons: {'fallback': 133, 'rule 0': 92}.
- two-action-kv status counts: {'completed': 215, 'no_answer': 10, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.

## Machine-state checks

No power-state warnings in complete blocks.

## Evidence and reproduction

[Frozen protocol](protocol.json), [policies](policies.json), [cohort](cohort.json), [source/input hashes](SHA256.json), [calibration](calibration.json), [hardware](hardware.json), [summary and all intervals](summary.json), [scored target records](scored.jsonl), [cell metrics](cells.csv), [background by each arrival phase](background-by-phase.csv), [target phase counts](targets-by-phase.csv), [policy choices and signals](policy-decisions.csv), [allocation accounting](job-accounting.json).

Background constraints use failure-aware nearest-rank p95 for every seed and each of the eight measurement arrival phases; the CSV also preserves interpolated p95 among completed requests. A failed request occupies the infinite tail. Arrival phases can differ from completion phases. Phase GPU attribution is approximate because it uses whole-cell token shares.

Raw complete and partial traces, logs, checkpoints and immutable input bundle: `evaluation-results/controller-absolute-ladder-20261202T134140Z`. Only complete eight-condition blocks enter these comparisons. No evaluation outcome changed policies or mixtures.

The cohort excludes the prior 50-question A6000 pilot. Earlier MATH-500 work means it is not an untouched benchmark. Removing width alone is the intervention; threshold, stale-signal fallback and other serving settings remain frozen.

## Transition diagnostics

Tables report server counters, waiting requests and KV usage during the measurement window. Plots retain the full trace, including warm-up (gray) and drain (unshaded), so plotted cumulative preemptions can exceed the measurement-window totals. Request latencies follow measured arrivals through completion. Dotted KV lines mark the original 0.5 and 0.8 thresholds; the new controller uses only 0.5.

- [seed-20261204-1-0](figures/seed-20261204-1-0.png)
- [seed-20261204-kv-ladder](figures/seed-20261204-kv-ladder.png)
- [seed-20261204-4-0](figures/seed-20261204-4-0.png)
- [seed-20261204-1-2048](figures/seed-20261204-1-2048.png)
- [seed-20261204-mix-kv-ladder](figures/seed-20261204-mix-kv-ladder.png)
- [seed-20261204-mix-two-action-kv](figures/seed-20261204-mix-two-action-kv.png)
- [seed-20261204-two-action-kv](figures/seed-20261204-two-action-kv.png)
- [seed-20261205-4-0](figures/seed-20261205-4-0.png)
- [seed-20261205-1-2048](figures/seed-20261205-1-2048.png)
- [seed-20261205-mix-two-action-kv](figures/seed-20261205-mix-two-action-kv.png)
- [seed-20261205-1-0](figures/seed-20261205-1-0.png)
- [seed-20261205-two-action-kv](figures/seed-20261205-two-action-kv.png)
- [seed-20261205-kv-ladder](figures/seed-20261205-kv-ladder.png)
- [seed-20261205-mix-kv-ladder](figures/seed-20261205-mix-kv-ladder.png)
- [seed-20261206-kv-ladder](figures/seed-20261206-kv-ladder.png)
- [seed-20261206-mix-two-action-kv](figures/seed-20261206-mix-two-action-kv.png)
- [seed-20261206-mix-kv-ladder](figures/seed-20261206-mix-kv-ladder.png)
- [seed-20261206-two-action-kv](figures/seed-20261206-two-action-kv.png)
- [seed-20261206-1-2048](figures/seed-20261206-1-2048.png)
- [seed-20261206-4-0](figures/seed-20261206-4-0.png)
- [seed-20261206-1-0](figures/seed-20261206-1-0.png)

## Replication completion and accounting

3/3 seed blocks completed. GPU allocation: 12583 seconds (3.495 hours). GPU and watchdog allocations have ended. The original one-seed study is retained separately.

[Final status](final-status.json), [Slurm accounting](slurm-accounting.txt), [replication input checks](preflight.json), [validation](validation.json).

The independent run audit passed 4904 checks. All 192 condition/phase background checks are reported; 10 failed the loose target.

[Run integrity audit](integrity-audit.json), [full-trace versus measurement telemetry](telemetry-windows.csv), [figure sources](figure-sources.json).

![Condition overview](figures/condition-overview.png)

![Paired efficiency differences](figures/paired-efficiency.png)

[Overview PDF](figures/condition-overview.pdf), [paired differences PDF](figures/paired-efficiency.pdf).

[Interpretation and routing diagnostics](INTERPRETATION.md) · [Calibration diagnosis](CALIBRATION.md)
