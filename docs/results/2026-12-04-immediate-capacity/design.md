# Immediate admission at the mixed-load capacity boundary

## Registered question

Which of the 7.00 and 7.25 reference peaks meets the 24.745878-second background p95 deadline at 10% and 20% planned target output work? Repeat the 7.50 reference peak in the same allocations. The prior immediate-admission run passed 15/16 and 14/16 intervals at 7.50, respectively. [Earlier experiment](../2026-12-04-admission-pacing/README.md)

## Workload and serving

Reuse the four previous panel seeds, frozen MATH prompts, question pools, background payloads and generation seeds. Generate all rates from the same master stream by seeded thinning. Recreate the eight 7.50 traces and verify their hashes against the earlier experiment. At each rate the two target shares replace background work with real targets using the same historical target cost of 709.3125 output tokens. Record both the realized target token share and actual background request rate.

Each cell has a 45-second warmup followed by four 50-second intervals alternating between pressure and recovery. The 7.00 reference offers 350 and 121 background requests per pressure and recovery interval before substitution. At 7.25, the two pressure intervals contain 362 and 363 offers and the two recovery intervals contain 125 and 126. Reverse the order of the two counts across panels so the combined rates are exactly 7.25 and 2.51 requests/s. The 7.50 reference uses 375 and 130 offers, or 7.50 and 2.60 requests/s.

Use the earlier immediate-release harness, Qwen3-1.7B BF16 on one L40S, 111,328 KV tokens, one direct generation and a 2,048-token target cap. Each of the 24 cells starts a fresh server. Each panel runs all six conditions on one physical GPU. Alternate target shares and counterbalance the rate order. All six conditions finish regardless of intermediate results.

## Decision and audit

For each rate and share, require all 16 original-offer background interval p95s across four panels to meet the deadline. Use the nearest-rank percentile and put failed, timed-out, censored or rejected offers in the infinite tail. A missing or empty interval cannot pass. Score every target, including missing answers. Report timely and eventual target accuracy, timely background deliveries, worst interval p95, deadline margin and timely whole-server throughput including warmup and drain.

Report the highest passing new peak for each share and the highest common peak supported across all lower tested rates. If a lower rate fails and a higher rate passes, show the nonmonotonic result. Evaluate the 7.50 repeat separately from the earlier run and compare the same 16 intervals per share by seed and quarter. A repeatable pass at 7.50 requires all intervals in both campaigns to pass. The resulting limits describe the sampled waveforms and panels.

Verify each replay against its frozen offers, completion timestamps, answer text, decoding seed, output cap, effective cache and raw telemetry. Compute background p95s and throughput independently from the raw logs. Keep the 7.50 comparison separate from the counts for new 7.00 and 7.25 measurements.
