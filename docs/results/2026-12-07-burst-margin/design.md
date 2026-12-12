# Finding latency margin on ten-minute L40S bursts

The previous 6.00 reference requests/s condition passed 48/48 intervals in each original repetition and 46/48 on four held-out arrival excerpts. On held-out excerpts 3 and 4 the two missed intervals reached 27.34 s and 57.90 s. Their engine queue p95s reached 7.84 s and 37.95 s. [Previous measurements](../2026-12-06-lower-burst-capacity/INTERPRETATION.md)

## Workloads and controls

Replay both previously missed ten-minute excerpts. Use their exact archived 6.00 request files. Keep the 45 s warmup, immediate admission, pinned Qwen3-1.7B BF16 on one L40S, 111,328 cache tokens, the 2,048-token cap and 10% planned MATH token work. The primary outcome is background p95 at or below 24.74587801564485 s in every fixed 50 s interval, timed from the original offer. Use nearest rank and count failed background requests as infinite latency.

Thin 6.00 to 5.50 and then to 5.00. For each stream, scale the original ten-minute offer count by the candidate rate divided by six and apportion the rounded count across the original intervals. Remove evenly separated chronological ranks within each interval. Retain timestamps, question identities, background payloads and decoding seeds. Check that planned token work follows the rate within 1% and the planned MATH share is within one percentage point of 10%. The reference peaks correspond to 300, 275 and 250 background-equivalent offers in the busiest fixed 50 s interval. The ten-minute reference totals are 2,422, 2,220 and 2,018 respectively.

Before serving, select four additional disjoint 4,096-row BurstGPT windows, one per chronological quarter, using the previous selection rule, seeds 20262210–20262213 and excluding all eight previously measured windows. For each new window map the original panel's ordered 6.00 payload sequence onto distinct recorded arrival rows using the reference interval weights. Each lower-rate request inherits its mapped time. Freeze the schedules before inspecting any GPU outcomes. Only arrival patterns are held out.

## Decisions and budget

1. Compare 6.00 and 5.50 on both difficult excerpts twice. Pair the two rates on one physical GPU with a fresh server per rate. Start with 6.00 on excerpt 3 and 5.50 on excerpt 4. Reverse both orders in the second repetition. These four allocations use eight starts.
2. If 5.50 passes all 48 screening intervals, test it once on each of the six remaining known traces (four original and the two other previous validation traces). If all 72 intervals pass, test once on each of the four new traces. Confirmation requires all 48 new intervals to pass as well.
3. If 5.50 misses during screening, test 5.00 twice on both difficult traces. If all 48 intervals pass, spend the six remaining starts on the six other known traces. If either repeat misses, stop. The 5.00 rate remains provisional until it receives an independent confirmation.
4. If 5.50 passes screening but misses on the other known traces, spend the last four starts testing 5.00. Prioritize those misses by worst p95, then use remaining slots on the previous difficult traces, excerpt 4 before 3. A miss on a new trace at 5.50 exhausts the budget and rules out confirmation.

Limit the experiment to 18 server starts. Verify the frozen inputs, raw clocks, background interval membership, GPU pairing, and independently regraded MATH answers. Report passing intervals, worst p95 and margin, engine queue and client dispatch p95s for missed intervals, timely background completions, timely correct MATH answers, and timely deliveries per whole-server second. Report submitted, pending and completed Slurm jobs separately when queueing extends beyond six hours.
