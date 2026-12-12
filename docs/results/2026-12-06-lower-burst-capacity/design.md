# Lower offered rates on ten-minute burst traces

The previous 7.00 reference requests/s condition missed the 24.745878-second background p95 deadline on all four BurstGPT excerpts. Test 6.00 and 6.50 with immediate admission, Qwen3-1.7B BF16 on an L40S, a 111,328-token KV cache, a 2,048-token output cap and 10% planned target work. Keep the 45-second warmup and twelve 50-second measured intervals per start. [Earlier measurements](../2026-12-05-long-burst-capacity/INTERPRETATION.md)

## Original excerpts and exact repeats

Use the four original time-scaled excerpts and their original MATH panels. Thin the 7.00 trace to 6.50, then to 6.00. Allocate the rounded reference totals of 2,624 and 2,422 per ten minutes proportionally to the original 50-second counts, fixing the busiest bin at 325 and 300 respectively. These are background-equivalent reference rates before MATH substitution. For each measured stream, scale its original offer count by 6.50/7 or 6/7 and apportion the rounded total proportionally over the original intervals. Within each interval and stream, remove evenly distributed **event ranks**. Every retained user keeps the original timestamp, payload, identity and decoding seed. Keep the warmup identical. Verify that planned token work is within 1% of the scaled original and the target share is within one percentage point of 10%.

Run both rates on the same physical L40S per excerpt and repetition, restarting the server each time. In repetition one run 6.00 first for excerpts one and four and 6.50 first for excerpts two and three. Reverse each order in repetition two and replay byte-identical trace files. This makes 16 primary server starts.

## Prospective confirmation

Before any primary GPU result, select four new 4,096-row excerpts, one per chronological quarter of the same pinned BurstGPT file. Use the earlier selection criteria, exclude windows that overlap any original excerpt, and use seeds 20262110–20262113. Use the full chronological order of the original 6.50 payloads from the corresponding panel. Map them to distinct source rows apportioned over the new interval counts, preserving their order. Each shared 6.00 request inherits that exact new time. The two rates therefore keep their complete workload composition, question IDs and decoding seeds between original and new excerpts. Freeze both candidates' confirmation inputs before screening. Only the arrival patterns are held out. [Source and selection criteria](../2026-12-05-long-burst-capacity/design.md)

Advance each rate that passes all 48 intervals in **each** original repetition. Run every advancing rate once on each of the four new excerpts. If both advance, pair them on the same GPU in the first repetition's balanced order. A confirmed rate must also pass all 48 new intervals. If neither advances, stop after screening and record the misses. One failed interval is sufficient to rule out a rate under this criterion, regardless of aggregate throughput.

## Measurements

Use nearest-rank p95 from original offer to completion and put failed background requests in the infinite tail. Report every interval, the worst p95, timely background requests, timely correct MATH answers, whole-server timely deliveries/s and generation pauses of at least ten seconds with active requests. Count timely deliveries over the monitored wall time, including warmup and drain as in the original benchmark. Independently regrade answers and cross-check the request clocks and measured GPU cache. Evaluate the lower rates with the same controller configuration used in the earlier burst experiment.
