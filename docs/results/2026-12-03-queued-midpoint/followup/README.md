# L40S follow-up

Slurm job 14237947 used 0.85 GPU-hours. It completed the tenth matched target panel and two paired background cache tests.

Together, the allocations measured 480 distinct questions and 1,920 target offers. Each panel compared all five strategies within one session. Across-session estimates are supplementary.

| Comparison | Target efficiency change (%) | Timely accuracy change (points) | Whole-server goodput change (%) |
|---|---:|---:|---:|
| 1,536 versus 2,048 | +13.8 [+6.8, +21.0] | +1.9 [-0.8, +4.6] | +7.1 [+4.5, +10.3] |
| Queue-aware versus load-blind | -3.9 [-9.5, +2.0] | -1.5 [-4.0, +1.0] | -0.4 [-2.7, +1.8] |

[Across-session results](across-session.json) · [Paired offers](across-session-targets.csv)

Doubling the KV cache changed background deliveries within 24.75 seconds from 1,218/2,148 to 2,007/2,148, a change of +36.7 points. The changes by seed ranged from +33.6 to +39.9 points.

| Seed | Cache tokens | Timely / offered | Background p95 misses | Peak waiting | Peak running | Preemptions | Mean GPU power (W) | GPU memory (MiB) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20261401 | 55,664 | 546/1074 | 4/4 | 140 | 128 | 1976 | 312 | 12172 |
| 20261401 | 111,328 | 974/1074 | 3/4 | 48 | 128 | 0 | 312 | 18399 |
| 20261402 | 111,328 | 1033/1074 | 1/4 | 43 | 128 | 0 | 310 | 18397 |
| 20261402 | 55,664 | 672/1074 | 4/4 | 122 | 128 | 2552 | 312 | 12176 |

Mean pressure-quarter p95 fell by 9.95 seconds across the two pairs. The extra cache used about 6.1 GiB more GPU memory. Four of eight quarters still missed the deadline with the larger cache.

![Waiting requests and background p95 with two KV cache sizes](cache-response.png)

[Printable figure](cache-response.pdf) · [Cache measurements](cache-cells.csv) · [Paired quarters](cache-quarters.csv)

The two background traces qualified the larger cache for a separate mixed-traffic replay with 48 real target answers per cache size. [Mixed-traffic check](../mixed-cache/README.md)

[Cache design](cache-design.md) · [Continuation design](continuation-design.md) · [Slurm accounting](slurm-accounting.txt)
