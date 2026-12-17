# Two-replica validation on reserved BurstGPT windows

The original two repetitions on excerpt 4 were still queued when this follow-up was specified. Their existing audit and independent verification determine whether any additional GPU job is submitted. The source is the frozen December 9 workload at protocol SHA-256 `38b65573c04c73b64ef07830315929fe0ac40d226d01cd2fb1968f229465c6f6`. [Parent design](../2026-12-09-burst-interference/design.md)

Advance only if two replicas pass all 24 background intervals and the paired lower 95% bounds on both timely and eventual MATH accuracy are at least −5 percentage points against one replica. Record the original verified results, each failed interval's queue and dispatch latency, and timely deliveries and correct answers per active GPU-hour. If the gate fails, finish with those diagnostics.

On a pass, use the parent's four reserved `new-1` through `new-4` traces at the same 5.00 reference peak. Keep demand, original offer clocks, questions, decoding seeds, 2,048-token MATH cap, cache size, model and assignment rule fixed. Each allocation compares one and two replicas on one two-L40S node. Alternate the arm order across windows. This is a new four-pair study with 12 planned server starts. Recoverable failed allocations keep their receipts and follow the original retry policy.

Require all 48 held-out background p95s to meet 24.74587801564485 seconds and the same two MATH quality bounds. Report results per window and pooled arm totals, including active and allocated GPU-hours. The matched client and raw-request audit use the parent's frozen source. The study writes its receipts and comparisons under the active checkout's `evaluation-results/replica-validation-20261212`; the future jobs do not edit tracked reports.
