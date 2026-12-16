# Known-load switching: interpretation

## Outcome

Slurm job 14385075 completed all 15 cells (three complete matched panels) on one RTX A6000, node ins080. Allocation lasted 3,674 seconds, including preparation, within the authorized 7,200-second ceiling. The allocation is released. There were 180 distinct questions and 720 target generations across four answering policies. All target transports completed; missing boxed answers remain failures for accuracy.

| Policy | Correct within 87 seconds | Target output tokens | Timely deliveries / full cell second |
|---|---:|---:|---:|
| Fixed direct | 129/180 (71.67%) | 128,029 | 1.8479 |
| Fixed reasoning | 135/180 (75.00%) | 309,502 | 1.8157 |
| Known-load switching | 136/180 (75.56%) | 206,977 | 1.8410 |
| Matched random | 133/180 (73.89%) | 221,399 | 1.8337 |

Delivery rates are pooled timely correct target answers plus timely background completions, divided by the sum of whole-cell elapsed seconds, including warmup and drain. They are not pure MATH throughput or independent estimates of sustained capacity. Target tokens are measured output, not attributed GPU time. All 1,123 measured background offers per condition finished within 30 seconds.

Known-load switching gained seven timely correct answers versus fixed direct, one versus fixed reasoning, and three versus matched random. It used 33.13% fewer target output tokens than fixed reasoning. These descriptive results do not establish a reliable routing benefit; gains and losses by panel are in paired.csv. No equivalence inference is justified from three panels.

## The intended contention mechanism was not exercised

The finite-burst calibration yielded C=3.4387 requests/s, producing low/high background rates of 0.8597/2.9229 requests/s. Across all 15 cells, the 199 measured telemetry samples per cell recorded zero waiting requests. Brief gaps between samples cannot be ruled out, but no sampled waiting or sustained queue was observed. The largest background request latency was under 5.6 seconds. Every target response finished within 30 seconds; therefore eventual, 30-second and 87-second correctness counts coincide. Every condition passed all 12 background interval checks.

The rates differed as prescribed, but did not produce the queue-pressure contrast needed to test whether load-aware allocation avoids deadline failures. The calibration was explicitly a finite-burst throughput proxy rather than sustained capacity; this run demonstrates that it did not establish the intended contention regime. We should have required a background-only pressure qualification before spending the evaluation budget on all policies. The protocol was followed, but the planned stress condition was not achieved.

Consequently this is a valid low-contention policy comparison, not decisive evidence that adaptive computation cannot beat fixed actions. Nor does the small numerical advantage in correct answers prove that knowing load helped: the schedule also partitions questions between actions, and only one matched random assignment per panel was tested. Whole-cell delivery-rate differences are small and sensitive to last-request drain time.

## Next experiment, if separately authorized

Do not simply repeat these same rates with more questions. First qualify the workload using background-only stages on the selected GPU: verify a low phase with little waiting, a high phase with sustained measured waiting, and recovery after the burst. Freeze the accepted workload and deadlines before evaluating answer policies. Retain a feasibility check; a workload whose background alone cannot meet the required deadline does not provide a clean setting for claiming constrained target-routing superiority. A pressure-qualified workload can still fail the feasibility test, in which case report that boundary rather than silently changing the deadline.

Then replay the frozen four-policy comparison with the same workload and independent run repetitions. If no suitable low/high regime is found within the authorized calibration budget, stop and report qualification failure. This separates a failed manipulation from a failed controller. No replacement job has been submitted.

## Verification

Frozen local and remote inputs match; all 15 event streams preserve the same within-panel timestamps and identities; realized action assignments match the frozen maps. No policy cell contains transport errors, timeouts, drops or censored records. Raw answers, telemetry, environment, server command and logs are retained under results/job-14385075. CPU grading uses the existing math_verify-based repository grader. See audit.json and accounting.json. MATH-500 was previously explored; the 180 questions are not a new benchmark.
