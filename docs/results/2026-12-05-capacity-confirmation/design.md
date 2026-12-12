# Replaying the generation pause and checking capacity on fresh workloads

The original 7.25 requests/s, 20% target-work run on panel 20261701 missed two background deadlines. Generation stopped advancing for 22.1 seconds while 35 requests were running. The other proposed operating points passed every interval in four panels. [Original measurements](../2026-12-04-immediate-capacity/README.md) · [Pause evidence](../2026-12-04-immediate-capacity/serving-pause.md)

## Exact replay

Replay the archived offers, prompts, decoding seeds and order on six fresh server starts. Pair an original-logging control and a diagnostic run on the same L40S in each of three allocations. Use control first, diagnostic first, control first. Enable vLLM's per-iteration timing only in the diagnostic runs. Sample process CPU time and main-thread scheduler wait for the engine, API server and client twice per second in those runs. Record GPU utilization and generation counters in every run. Compare logging modes within allocations to expose any effect of instrumentation.

A recurrence requires at least 10 seconds of an unchanged generation-token counter with active requests inside the measurement window. A missing or invalid reading or a gap greater than 2.5 seconds breaks a sequence. Report shorter pauses, interval p95s and the longest observed engine iteration. Inspect CPU and engine timing around any recurrence. Three pairs can establish that a pause recurs, but cannot rule out a rare pause or determine the original cause by themselves. Count every missed interval in the results.

## Fresh workload confirmation

Use new arrival and generation seeds 20261801–20261804 with four disjoint MATH question panels. Exclude MATH-500, the earlier pacing and immediate-capacity question pool, and measured questions from the earlier capacity and routing follow-up. Keep the original test split, prompt template and level-stratified selection. Record overlap with the older exploratory studies. Within a panel, reuse the same master arrival stream and questions across settings.

Each panel gets three fresh server starts on one L40S with the original logging. Test reference peaks of 7.00 requests/s at 10% and 20% planned target work, and 7.25 at 10%. In that order label the settings A, B and C. Run ABC, BCA, CAB and CBA across the four panels. Retain immediate admission, the fixed 2,048-token cap, the 111,328-token KV cache, 45 seconds of warmup and four alternating 50-second intervals. The reference peaks describe the background stream before MATH requests replace some output work.

For each setting, require all 16 fresh background interval p95s to meet the original 24.745878-second deadline. Measure from the original offer, place failed requests in the infinite tail and use nearest-rank p95. Report the worst interval, margin, timely target accuracy and whole-server timely throughput. Report the two campaigns separately. A setting must pass both to count as confirmed. If any setting misses, identify its panel and interval and retain the miss. Execute all three settings regardless of interim outcomes.
