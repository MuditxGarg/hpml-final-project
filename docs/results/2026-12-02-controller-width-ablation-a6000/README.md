# Controller width ablation on RTX A6000

Read the [interpretation and next steps](INTERPRETATION.md) for the conclusion, uncertainty and resource accounting. The study has ended; both Slurm jobs completed successfully.

1 of 3 planned seed blocks completed; 8 cells, 525 target decisions, 75 distinct questions. Seeds repeat questions and are not independent question samples.

Primary difference, two-action controller minus cheap: **-1.332 (95% CI -2.012 to -0.804) correct on-time answers per attributed GPU-second**. The prespecified efficiency claim is not established by this study.

The new controller violated the loose background target in 0 of 8 seed/phase checks. Frozen latency targets: tight 13.777s, loose 27.554s. Fresh light/contended rates: 2.1279/3.9517 requests/s.

GPU seconds are estimated from generated-token share of whole-cell wall time. Background is synthetic; target answers are real and graded. Intervals resample paired questions with all seed replicates together. Secondary intervals are pointwise. One serving seed was observed, so seed-to-seed variation is unmeasured.

![Condition overview with question-bootstrap intervals](figures/condition-overview.png)

[Overview PDF](figures/condition-overview.pdf), [paired efficiency differences](figures/paired-efficiency.png), [paired differences PDF](figures/paired-efficiency.pdf), [figure sources](figure-sources.json).

## Pooled conditions

| Condition | Accuracy | Correct within loose | Correct within loose / attributed GPU-s | Whole-cell goodput / s | Preemptions in measurement window |
|---|---:|---:|---:|---:|---:|
| 1:0 | 0.733 | 0.733 | 2.887 | 2.685 | 0 |
| 1:2048 | 0.760 | 0.640 | 1.158 | 2.629 | 0 |
| 4:0 | 0.720 | 0.693 | 0.789 | 2.655 | 87 |
| kv-ladder | 0.720 | 0.680 | 1.015 | 2.654 | 48 |
| mix-kv-ladder | 0.747 | 0.613 | 0.987 | 2.661 | 142 |
| mix-two-action-kv | 0.720 | 0.640 | 1.424 | 2.653 | 0 |
| two-action-kv | 0.707 | 0.667 | 1.555 | 2.668 | 0 |

## Secondary paired differences

| New controller minus | Correct within loose | Correct within loose / attributed GPU-s |
|---|---:|---:|
| 1:0 | -0.067 (95% CI -0.160 to +0.027) | -1.332 (95% CI -2.012 to -0.804) |
| 1:2048 | +0.027 (95% CI -0.067 to +0.120) | +0.397 (95% CI +0.140 to +0.708) |
| 4:0 | -0.027 (95% CI -0.133 to +0.080) | +0.766 (95% CI +0.497 to +1.054) |
| kv-ladder | -0.013 (95% CI -0.080 to +0.053) | +0.540 (95% CI +0.249 to +0.841) |
| mix-kv-ladder | +0.053 (95% CI -0.053 to +0.160) | +0.568 (95% CI +0.257 to +0.883) |
| mix-two-action-kv | +0.027 (95% CI -0.067 to +0.107) | +0.131 (95% CI -0.218 to +0.492) |

## Per-seed results

| Seed | Condition | Correct / jobs (loose) | Attributed efficiency | Background p95 (s) | Violating phases / 8 | Preemptions in measurement window |
|---|---|---:|---:|---:|---:|---:|
| 20261204 | 1:0 | 55/75 | 2.887 | 16.101 | 0 | 0 |
| 20261204 | kv-ladder | 51/75 | 1.015 | 18.749 | 0 | 48 |
| 20261204 | 4:0 | 52/75 | 0.789 | 19.083 | 0 | 87 |
| 20261204 | 0:0 | 0/0 | — | 14.875 | 0 | 0 |
| 20261204 | 1:2048 | 48/75 | 1.158 | 18.400 | 0 | 0 |
| 20261204 | mix-kv-ladder | 46/75 | 0.987 | 18.928 | 0 | 142 |
| 20261204 | mix-two-action-kv | 48/75 | 1.424 | 17.576 | 0 | 0 |
| 20261204 | two-action-kv | 50/75 | 1.555 | 17.582 | 0 | 0 |

## Actual policy shares and failures

- 1:0 status counts: {'completed': 71, 'no_answer': 4, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- 1:2048 status counts: {'completed': 75, 'no_answer': 0, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- 4:0 status counts: {'completed': 74, 'no_answer': 1, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- kv-ladder: {'1:0': 13, '1:2048': 40, '4:0': 22}; reasons: {'fallback': 13, 'rule 0': 40, 'rule 1': 22}.
- kv-ladder status counts: {'completed': 73, 'no_answer': 2, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- mix-kv-ladder: {'1:0': 3, '1:2048': 49, '4:0': 23}; reasons: {'mixture': 75}.
- mix-kv-ladder status counts: {'completed': 74, 'no_answer': 1, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- mix-two-action-kv: {'1:0': 24, '1:2048': 51}; reasons: {'mixture': 75}.
- mix-two-action-kv status counts: {'completed': 72, 'no_answer': 3, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.
- two-action-kv: {'1:0': 33, '1:2048': 42}; reasons: {'fallback': 33, 'rule 0': 42}.
- two-action-kv status counts: {'completed': 73, 'no_answer': 2, 'timeout': 0, 'error': 0, 'censored': 0, 'drop': 0}.

## Machine-state checks

No power-state warnings in complete blocks.

## Evidence and reproduction

[Frozen protocol](protocol.json), [policies](policies.json), [cohort](cohort.json), [source/input hashes](SHA256.json), [calibration](calibration.json), [hardware](hardware.json), [summary and all intervals](summary.json), [scored target records](scored.jsonl), [cell metrics](cells.csv), [background by each arrival phase](background-by-phase.csv), [target phase counts](targets-by-phase.csv), [policy choices and signals](policy-decisions.csv), [allocation accounting](job-accounting.json).

[Final status](final-status.json), [Slurm accounting including job steps](slurm-accounting.txt), [test validation](validation.json), [run integrity audit](integrity-audit.json), [pre-execution timing amendment](pre-execution-amendment.json).

Background constraints use failure-aware nearest-rank p95 for every seed and each of the eight measurement arrival phases; the CSV also preserves interpolated p95 among completed requests. A failed request occupies the infinite tail. Arrival phases can differ from completion phases. Phase GPU attribution is approximate because it uses whole-cell token shares.

Raw complete and partial traces, logs, checkpoints and immutable input bundle: `evaluation-results/controller-width-ablation-20261202T062010Z`. Only complete eight-condition blocks enter these comparisons. No evaluation outcome changed policies or mixtures.

The cohort excludes the prior 50-question A6000 pilot. Earlier MATH-500 work means it is not an untouched benchmark. Removing width alone is the intervention; threshold, stale-signal fallback and other serving settings remain frozen.

## Transition diagnostics

Tables report server counters, waiting requests and KV usage during the measurement window, from 60 to 439.580 seconds. Plots retain the full trace, including warm-up (gray) and drain (unshaded). The original controller had 48 measurement-window preemptions and 111 over the full trace; fixed width had 87 and 138, respectively. The two-action controller had zero in both. [Telemetry windows](telemetry-windows.csv) records both scopes. Request latencies follow requests arriving during the measurement window through completion. Dotted KV lines mark the original 0.5 and 0.8 thresholds; the new controller uses only 0.5.

- [seed-20261204-1-0](figures/seed-20261204-1-0.png)
- [seed-20261204-kv-ladder](figures/seed-20261204-kv-ladder.png)
- [seed-20261204-4-0](figures/seed-20261204-4-0.png)
- [seed-20261204-1-2048](figures/seed-20261204-1-2048.png)
- [seed-20261204-mix-kv-ladder](figures/seed-20261204-mix-kv-ladder.png)
- [seed-20261204-mix-two-action-kv](figures/seed-20261204-mix-two-action-kv.png)
- [seed-20261204-two-action-kv](figures/seed-20261204-two-action-kv.png)
