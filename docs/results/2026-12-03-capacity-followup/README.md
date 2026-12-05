# Serving capacity, recorded bursts and controllable work

**Keep the 111,328-token KV cache and fixed 2,048-token generation as the serving reference.** At 7.5 peak background requests/s, the larger cache met the deadline in all 16 intervals and raised timely throughput by 49.0%. At both higher target shares, queue-aware shortening delivered fewer timely requests per second than random shortening at the identical quota.

Three experiments used 64 matched cells, 7,581 target offers on 1,644 distinct MATH questions and 62,400 synthetic background offers. The latency deadline was 24.75 seconds. A setting clears a workload when its background p95 meets that deadline in all 16 intervals across four panels. [Frozen design](design.md) · [Boundary assignments](protocol.json) · [Follow-up data and orders](followup-protocol.json)

## Capacity boundary

| Peak / recovery background offers/s | KV tokens | Intervals passing | Worst p95 (s) | Timely correct | Eventual correct | Timely background | Goodput / s | Preemptions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 6.50 / 2.24 | 55,664 | 15/16 | 24.99 | 124/192 | 125/192 | 3,427/3,496 | 3.505 | 4,898 |
| 6.50 / 2.24 | 111,328 | 16/16 | 19.52 | 118/192 | 119/192 | 3,496/3,496 | 3.557 | 0 |
| 7.00 / 2.42 | 55,664 | 4/16 | 28.91 | 122/192 | 126/192 | 3,124/3,768 | 3.198 | 7,405 |
| 7.00 / 2.42 | 111,328 | 16/16 | 22.01 | 123/192 | 125/192 | 3,768/3,768 | 3.837 | 0 |
| 7.50 / 2.60 | 55,664 | 0/16 | 34.34 | 113/192 | 120/192 | 2,675/4,040 | 2.737 | 8,435 |
| 7.50 / 2.60 | 111,328 | 16/16 | 24.43 | 122/192 | 124/192 | 4,016/4,040 | 4.078 | 0 |

Across this sweep and the preceding 6.00 test, the highest measured passing peaks were 6.00 requests/s with the original cache and 7.50 with the larger cache. At 7.50, the larger cache used an additional 6.07 GiB of GPU memory on average. GPU energy per timely delivery fell from 108.6 to 72.8 joules. [Per-condition measurements](conditions.csv)

At that peak, 1,341 background requests arrived late with the original cache and on time with the larger one. For those same requests, median client latency fell by 7.03 seconds. The paired median reductions were 3.44 seconds in engine queue time and 3.55 seconds in generation time. [Matched request timings by cache](cache-timing.json)

The selection rule chose the 7.98 peak and 2.76 recovery workload. The later Azure replays matched its mean demand. The earlier 7.98 anchor was measured in the preceding experiment. [Prior operating points](../2026-12-03-cache-budget-load/README.md) · [Every interval](quarters.csv)

## Held-out Azure bursts

Each shape offered the same 1,074 background requests and 48 real targets over 200 seconds per panel, or 5.37 background requests/s on average. The original timestamps were rescaled to this duration. The maximum consecutive time in busy 2-second bins distinguishes the eight disjoint excerpts. The pinned data are from the Azure Public Dataset, licensed CC BY 4.0 and attributed to Patel et al., Splitwise, ISCA 2024. [Azure source](https://github.com/Azure/AzurePublicDataset/tree/790921015d50dd6aae7f7e47f39ba0e235ad6b08) · [Excerpt row numbers](followup-protocol.json)

| Panel seed | Shorter burst (s) | Longer burst (s) | Short / long peak arrivals per 10 s, both streams |
|---:|---:|---:|---:|
| 20261611 | 4 | 6 | 71 / 79 |
| 20261612 | 4 | 8 | 72 / 85 |
| 20261613 | 4 | 10 | 72 / 86 |
| 20261614 | 4 | 10 | 77 / 92 |

| KV tokens | Burst | Intervals passing | Worst p95 (s) | Timely background | Timely correct | Goodput / s | Preemptions |
|---:|---|---:|---:|---:|---:|---:|---:|
| 55,664 | short | 13/16 | 26.79 | 4,166/4,296 | 124/192 | 4.083 | 3,669 |
| 55,664 | long | 7/16 | 36.00 | 3,109/4,296 | 110/192 | 3.046 | 5,621 |
| 111,328 | short | 16/16 | 18.59 | 4,296/4,296 | 119/192 | 4.271 | 0 |
| 111,328 | long | 16/16 | 24.01 | 4,290/4,296 | 120/192 | 4.259 | 0 |

Per-request timings below describe completed late background requests. Queue time ends when vLLM schedules the request. Generation time runs from the first to the last output token. The client deadline also includes dispatch, prefill and transport. Each component median uses available nonnegative measurements. The source timestamps can reset after preemption.

| KV tokens | Burst | Late backgrounds | Complete timing records | Median queue (s) | Median scheduled-to-first (s) | Median generation (s) | Median client latency (s) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 55,664 | short | 130 | 130 | 0.00 | 0.03 | 25.33 | 25.98 |
| 55,664 | long | 1,187 | 1,187 | 8.19 | 0.06 | 20.24 | 28.63 |
| 111,328 | short | 0 | 0 | — | — | — | — |
| 111,328 | long | 6 | 6 | 4.93 | 0.04 | 20.15 | 24.81 |

The longer-burst excerpts reduced pooled timely throughput by 25.4% on the original cache and by 0.3% on the larger cache. The original-cache effect varied across panels, from a 45.6% reduction to an 8.5% increase. For the 1,187 requests late only on the longer trace, median latency rose 11.92 seconds relative to the same payload on the shorter trace. Median paired increases were 6.97 seconds of engine queue time and 4.32 seconds of generation. The excerpts also differed in peak arrival rate. [Paired effects by panel and request](result.json)

Timing coverage and conditional medians include the square-wave boundary, both Azure shapes and routing. [Timely and late request groups](timing-summary.csv) · [Individual measurements](request-timing.csv.gz)

## Controller at higher target shares

The fixed policy uses a 2,048-token cap. The queue-aware policy and the seeded random policy shorten exactly one third of targets to 1,536 in each matched cell. Comparisons use the same arrivals and target-generation seeds within each share. Planned demand uses the historical fixed-policy target length. Measured shares and total demand below use the new fixed-policy completions.

| Planned share | Actual fixed-policy share | Policy | Shortened | Timely correct | Eventual correct | Timely background | Intervals passing | Worst p95 (s) | Goodput / s |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 10% | 9.9% | 2048 | 0/627 | 381/627 | 396/627 | 3,049/3,993 | 3/16 | 30.94 | 3.381 |
| 10% | 9.9% | blind-midpoint | 209/627 | 384/627 | 401/627 | 3,108/3,993 | 4/16 | 31.01 | 3.453 |
| 10% | 9.9% | queue-midpoint | 209/627 | 377/627 | 390/627 | 3,039/3,993 | 3/16 | 31.77 | 3.365 |
| 20% | 20.0% | 2048 | 0/1260 | 783/1260 | 829/1260 | 2,593/3,543 | 4/16 | 32.91 | 3.302 |
| 20% | 20.0% | blind-midpoint | 420/1260 | 783/1260 | 824/1260 | 2,673/3,543 | 4/16 | 32.60 | 3.404 |
| 20% | 20.0% | queue-midpoint | 420/1260 | 777/1260 | 816/1260 | 2,580/3,543 | 4/16 | 32.44 | 3.309 |

The fixed policy's actual total output changed by -0.08% between 10% and 20%. The registered demand and share check passed.

| Share | Queue-aware comparator | Goodput difference | Range across panels | Timely accuracy gap (points, 95% CI) | Eventual accuracy gap (points, 95% CI) |
|---:|---|---:|---:|---:|---:|
| 10% | fixed 2,048 | -0.5% | -2.9% to +2.7% | -0.6 [-2.7, +1.4] | -1.0 [-3.3, +1.4] |
| 10% | equal-share random | -2.6% | -6.1% to +0.9% | -1.1 [-2.9, +0.6] | -1.8 [-4.0, +0.5] |
| 20% | fixed 2,048 | +0.2% | -5.1% to +8.5% | -0.5 [-2.1, +1.1] | -1.0 [-2.7, +0.6] |
| 20% | equal-share random | -2.8% | -7.9% to +1.5% | -0.5 [-2.2, +1.2] | -0.6 [-2.5, +1.1] |

Both shares cleared the prespecified accuracy bounds against fixed 2,048. The queue-aware controller passed only 3/16 and 4/16 background latency checks, respectively. Random shortening improved pooled goodput over fixed generation by 2.1% and 3.1% and passed 4/16 latency checks at each share. [Registered checks and all comparators](result.json)

The queue rule issued all 629 of its shorter caps while requests were waiting. Every decision had a fresh signal. Across the two shares, 65 of those 629 selections had a fixed-run answer longer than 1,536 tokens. Queue routing reduced total output tokens by just 0.34% at the 10% share and 0.47% at the 20% share relative to fixed generation. [Assignments and fixed-run lengths](controller-actions.json) · [Output-token totals](conditions.csv)

Accuracy intervals use 10,000 paired resamples of target questions within panel and condition. Goodput counts timely correct targets plus timely background requests per wall-second, including warm-up and drain. Rates and timing apply to four panels per comparison on the measured L40S hardware.

![Capacity, recorded burst tail latency and routing goodput](serving-results.png)

[Printable figure](serving-results.pdf) · [Per-condition totals](conditions.csv) · [All matched effects and timing summaries](result.json) · [Target grades and actions](targets.csv) · [Raw checksums](raw-sources.json)

**Next experiment.** Compare admission pacing with the current scheduler during sustained peaks of 7.98 background requests/s on the larger cache, keeping the 2,048-token budget. Replay identical offers at both target shares and measure latency from each original offer time, including time held before admission. Count every rejected request against the deadline. Use a reference at 7.5 requests/s to measure how much throughput and latency margin the pacing recovers.

Independent verification reproduced 69,981 individual timing records and all 256 interval p95s. All background requests completed. The grader counted 548 target outputs without an extracted answer as incorrect. Both CPU suite runs passed all 136 tests. Slurm recorded 5.19 GPU-hours and 6 hours 47 minutes elapsed from the first GPU submission through final verification. All study jobs have ended. [Raw validation](raw-validation.json) · [Job accounting and hardware](accounting.json) · [CPU tests](cpu-tests.xml) · [Selected workload](selected-workload.json) · [Per-cell telemetry and energy](cells.csv)
