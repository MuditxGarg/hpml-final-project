# L40S confirmation measurements

The audit checked **18 fresh server starts, 19,064 measured offers and 72 background latency intervals**. [Audit receipts](verification.json) · [Registered protocol](protocol.json)

## Fresh workload panels

| Reference peak (requests/s) | Target work | Original passes | Fresh passes | Worst fresh p95 (s) | Margin (s) | Timely correct targets | Timely deliveries/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 7.00 | 10% | 16/16 | 16/16 | 24.36 | +0.39 | 354/552 | 3.810 |
| 7.00 | 20% | 16/16 | 16/16 | 23.94 | +0.80 | 717/1113 | 3.782 |
| 7.25 | 10% | 16/16 | 13/16 | 25.62 | -0.87 | 367/576 | 3.820 |

Settings that passed every interval in both campaigns were 7.00 at 10%, 7.00 at 20%.
The cutoff was 24.745878 seconds from the original offer. Throughput counts timely background requests and timely correct target answers per whole-server wall second. [Every interval](quarters.csv) · [Condition totals](conditions.csv) · [Request timings](request-timing.csv.gz) · [Target scores](targets.csv.gz)

![Background p95 for exact replays and fresh workload panels](capacity.png)

## The exact 7.25 requests/s replay at 20% target work

The original run met 2/4 deadlines and paused for 22.1 seconds. Each new pair ran the identical offers on one physical GPU, with a fresh server for each logging mode. [Original incident](../2026-12-04-immediate-capacity/serving-pause.md) · [Concurrent peer GPU](historical-peer.md)

| Pair | Logging | Passing intervals | Worst p95 (s) | Longest active flat counter (s) | Longest logged engine step in measurement (ms) |
|---:|---|---:|---:|---:|---:|
| 1 | Standard | 4/4 | 22.24 | 0.00 | — |
| 1 | Engine timing | 4/4 | 22.48 | 0.00 | 23.45 |
| 2 | Engine timing | 4/4 | 22.67 | 1.01 | 21.15 |
| 2 | Standard | 4/4 | 22.02 | 0.00 | — |
| 3 | Standard | 4/4 | 23.12 | 2.01 | — |
| 3 | Engine timing | 4/4 | 22.39 | 0.00 | 22.05 |

The registered pause of at least 10 seconds recurred in **0/6 exact replays**. The generation monitor recorded 0 gaps over 2.5 seconds in those measurement windows. Native engine durations are reported at millisecond precision. Their API log timestamps have one-second resolution. [Generation counters](generation-progress.csv) · [Engine and host time by interval](engine-host-windows.csv) · [Native iteration times](engine-iterations.csv.gz) · [Process CPU samples](host-cpu.csv.gz)

## Fresh intervals that missed the deadline

| Panel | Reference peak | Target work | Interval | Background p95 (s) |
|---|---:|---:|---|---:|
| 20261801 | 7.25 | 10% | interval-1 (pressure) | 25.60 |
| 20261804 | 7.25 | 10% | interval-1 (pressure) | 25.32 |
| 20261804 | 7.25 | 10% | interval-3 (pressure) | 25.62 |

## Next experiment

Use 7.00 requests/s as the common tested reference. Bracket the 10% operating point between 7.00 and 7.25 with fresh panels.
Keep lightweight generation and GPU counters during the longer run so that rare pauses can be captured across fresh starts.

## Reproduction

The Slurm allocations used 1.51 L40S GPU-hours. [Job accounting](accounting.json)

The merged checkout passed 205 CPU tests. The archive retains the individual response bodies and server logs. [CPU tests](cpu-tests.xml) · [Raw evidence hashes](raw-sources.json) · [Cell results](cells.csv)
