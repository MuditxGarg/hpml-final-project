# Immediate-admission capacity at 10% and 20% target work

**7.00 requests/s was the highest tested reference peak supported at both target shares.**

Four panels covered 24 fresh server runs, including eight exact-offer repeats at 7.50. The audit checked 25,760 original offers, including 5,154 targets on 1,185 distinct MATH questions. A setting clears the deadline when the failure-aware background p95 is at most 24.75 seconds in all 16 intervals. [Registered design](design.md) · [Frozen workloads and orders](protocol.json)

| Reference peak | Planned target work | Background checks passed | Worst p95 (s) | Margin (s) | Timely correct | Eventual correct | Timely background | Timely deliveries/s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 7.00 | 10% | 16/16 | 22.73 | +2.02 | 370/552 | 376/552 | 3,514/3,514 | 3.824 |
| 7.00 | 20% | 16/16 | 23.51 | +1.24 | 716/1,107 | 733/1,107 | 3,124/3,124 | 3.791 |
| 7.25 | 10% | 16/16 | 23.89 | +0.85 | 366/576 | 373/576 | 3,630/3,632 | 3.945 |
| 7.25 | 20% | 14/16 | 41.03 | -16.28 | 715/1,143 | 769/1,143 | 2,880/3,232 | 3.533 |
| 7.50 | 10% | 16/16 | 24.63 | +0.12 | 384/591 | 394/591 | 3,748/3,760 | 4.052 |
| 7.50 | 20% | 13/16 | 26.47 | -1.73 | 773/1,185 | 794/1,185 | 3,247/3,344 | 3.957 |

![Background p95 for each pressure and recovery interval across the four panels](capacity.png)

Each throughput value divides timely correct targets plus timely background deliveries by observed server seconds across the four panels, including warmup and drain. The margin is the deadline minus the slowest interval p95. [Condition totals and realized workload](conditions.csv) · [Per-panel measurements](cells.csv) · [Every interval](quarters.csv)

## The 7.50 repeat

The same eight traces were replayed byte for byte. The earlier results and the new results have separate denominators. [Previous study](../2026-12-04-admission-pacing/README.md) · [Matched interval p95s](anchor-repeat.csv)

| Target work | Earlier pass count | Repeat pass count | Passed both times | Changed outcome |
|---:|---:|---:|---:|---:|
| 10% | 15/16 | 16/16 | 15/16 | 1 |
| 20% | 14/16 | 13/16 | 13/16 | 1 |

## Operating range

- **10% target work.** The highest supported tested peak was 7.25 requests/s. The first tested peak without a consistent pass was 7.50 requests/s.
- **20% target work.** The highest supported tested peak was 7.00 requests/s. The first tested peak without a consistent pass was 7.25 requests/s.

These limits describe four matched square-wave panels. Peak and recovery rates refer to the background waveform before target substitution. The recovery rates were 2.42, 2.51 and 2.60 requests/s. The realized background pressure rates and target output shares are in the condition totals. Generation used one direct 2,048-token sample, the 111,328-token cache, and immediate admission on an L40S. Each panel ran all six settings on the same physical device. [Workload provenance](provenance.json) · [Device assignments](verification.json)

The independent check recomputed original-offer latencies, target grades, background percentiles and timely throughput from the raw logs. It also rechecked the historical 7.50 background percentiles for 32 matched intervals. [Verification](verification.json) · [Request timings](request-timing.csv.gz) · [Target grades](targets.csv) · [Raw evidence hashes](raw-sources.json)

All 148 CPU tests passed. [Test results](cpu-tests.xml)

Slurm recorded 1.97 L40S GPU-hours. [Resource accounting](accounting.json)
