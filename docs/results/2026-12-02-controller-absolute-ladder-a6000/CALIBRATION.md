# Calibrating a contended load on the A6000

The sustained tests selected **2.5 requests/s for light load** and **4.5 requests/s for contended load**. Idle p95 was 6.572 seconds. The frozen tight and loose targets were 13.144 and 26.288 seconds.

| Offered requests/s | Background p95 (s) | Completed | Peak waiting | Stable | Selected |
|---:|---:|---:|---:|---|---|
| 0.5 | 7.757 | 100.0% | 0 | yes | — |
| 1 | 8.314 | 100.0% | 0 | yes | — |
| 1.5 | 9.637 | 100.0% | 0 | yes | — |
| 2 | 9.968 | 100.0% | 0 | yes | — |
| 2.5 | 11.897 | 100.0% | 0 | yes | light |
| 3 | 13.202 | 100.0% | 0 | yes | — |
| 3.5 | 15.070 | 100.0% | 0 | yes | — |
| 4 | 14.987 | 100.0% | 0 | yes | — |
| 4.5 | 20.479 | 100.0% | 19 | yes | contended |
| 5 | 33.787 | 100.0% | 105 | no | — |

The scheduler offered Poisson traffic at each nominal rate. Rates qualify using actual delivery, backlog growth, queue telemetry and failure-aware p95. The earlier replication topped out at 1.957 requests/s. All seven rates were stable, with zero waiting and p95 at most 10.212 seconds, below its tight threshold of 13.230 seconds. The absolute ladder extended the offered range while retaining the same acceptance functions. [Rules](../../sustained-calibration.md) · [All three ladders](calibration-rungs.csv)

## Why the earlier ladder missed contention

All four bursts dispatched the same 64 requests and generated exactly 65,345 tokens per burst. The earlier studies used the finite-burst rate to scale their sustained ladders. Their proxies differed twofold. On the current server, immediately repeating the burst increased the rate by 7.2%.

| Experiment | Node | Burst wall time | Requests/s | Median request latency | Latest dispatch |
|---|---|---:|---:|---:|---:|
| Earlier comparison | ins083 | 21.054 s | 3.040 | 16.251 s | 26.0 ms |
| Failed replication | ins094 | 42.523 s | 1.505 | 31.724 s | 22.8 ms |
| Current, first burst | ins093 | 17.680 s | 3.620 | 15.249 s | 16.8 ms |
| Current, repeated | ins093 | 16.497 s | 3.880 | 14.490 s | 16.1 ms |

The server logged sampling-kernel JIT compilation during both earlier bursts. On the slower node, the third warning came six seconds after the first two. The server reported 0.1 generated tokens/s in an early ten-second sample, then seven waiting requests and 99.7% KV-cache usage later in the burst. On the current node, all three warnings appeared in the first burst. The repeat showed a higher prefix-cache hit rate. Warm-up, caching and queue state can all affect the burst. The available observations cannot isolate the cause of the earlier twofold difference. [Burst measurements](burst-summary.csv) · [Request latencies](burst-latencies.csv) · [Timestamped server samples](burst-server-log.csv)

![Sustained latency and empirical burst completion curves](figures/calibration-and-bursts.png)

The left panel divides each experiment’s background p95 by its own idle p95. The right panel shows all 64 request latencies from each burst. Earlier burst windows were reconstructed from file timestamps and elapsed time. The current bursts recorded explicit start and finish times. [Figure PDF](figures/calibration-and-bursts.pdf) · [Input hashes](calibration-sources.json) · [Plot source](calibration_diagnostic.py)
