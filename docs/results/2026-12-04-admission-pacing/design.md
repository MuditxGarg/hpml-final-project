# Admission pacing on the L40S

## Question and workload

Can FIFO admission pacing help the existing vLLM scheduler meet a 24.746-second end-to-end deadline at a sustained 7.98 requests/s peak? The reference waveform peaks at 7.5. Both use four 50-second intervals alternating between pressure and recovery, following identical 45-second warmups within each matched block. The recovery rates are 2.76 and 2.60, respectively. These rates describe the background waveform before some background work is replaced by real MATH targets. Each waveform is tested with 10% and 20% predicted target output work. Record actual background offers and realized target shares.

Use four fresh workload seeds and four disjoint MATH panels, excluding original MATH-500 and all reserved questions from the preceding queue, cache and capacity studies by ID and normalized problem text. Use the same frozen prompts, offers, decoding seeds and 2,048-token target cap within each three-policy comparison. Start a fresh Qwen3-1.7B BF16 server with 111,328 KV tokens for each cell. Run all three arms of a block on one L40S. Counterbalance arm order and interleave workloads.

## Admission policies

Compare immediate release to two FIFO token buckets replenishing at 7,250 or 6,500 estimated output tokens/s. These fixed rates bracket the middle of the gap between the preceding high workload's mean demand (about 5,580 tokens/s) and pressure demand (about 8,200 tokens/s). Each bucket holds one second of credit and starts full at the beginning of measurement. Warmup passes straight through. Credit carries across interval boundaries. All work is eligible for service in original offer order. Both streams spend credit from the same bucket. A background request costs its declared replay length. A target costs the preceding study's 709.3125-token mean regardless of its prompt, answer or eventual length. The schedule is computable from the offers seen so far. Neither the rate nor the queue uses future arrivals.

## Measurement and decision

Keep each original arrival, interval assignment, 120-second offer timeout, 120-second cohort drain, and 512-worker limit. Time each response from the original offer. Treat every rejected, timed-out, censored or otherwise unsuccessful background request as infinite latency for the nearest-rank p95. Count a target as timely only if its extracted answer is correct and arrives by the same deadline. Timely whole-server throughput is the sum of timely background deliveries and timely correct targets divided by the measured server wall time including warmup and drain. Pool counts and wall time across panels.

Evaluate each pacing rate separately against immediate release at each offered load and target share. A rate qualifies at an operating point if all 16 original-offer background interval p95s meet the deadline, its pooled timely throughput exceeds immediate release, and the lower 95% paired bootstrap bounds for both timely and eventual target accuracy are at least −5 percentage points. Use 10,000 paired question resamples within each fixed panel. Qualifying at both 7.98 target shares and retaining the latency and accuracy gates at both 7.5 reference shares is required for a general recommendation. These exploratory comparisons span four independent workload seeds.

Record planned and actual dispatch delay, server queue time, pressure and recovery outcomes by original arrival, and the checks that would appear to pass if the clock started at dispatch. Preserve raw request, GPU and server records, and verify original arrivals, output caps, grading, timestamps, token-bucket accounting, served counts and failure-aware p95s before publishing. Analyze all 48 cells regardless of intermediate results.
