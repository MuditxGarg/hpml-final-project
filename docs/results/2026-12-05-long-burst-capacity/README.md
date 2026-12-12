# L40S capacity on longer bursty arrival traces

The 7.00 reference missed at least one deadline. The paired test therefore provides no common operating point at these rates across all four excerpts.

Four disjoint BurstGPT excerpts were each replayed for ten minutes at 10% planned target work, with two fresh servers on one L40S per pair. The 7.00 and 7.12 figures are the busiest fixed 50-second reference background rates before MATH substitution. The reference means were 4.71 and 4.79 requests/s. The deadline was 24.745878 seconds. [Registered design](design.md) · [Source windows and orders](protocol.json) · [Verified offers](input-check.json)

| Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Margin (s) | Timely background | Timely correct targets | Timely deliveries/s | Actual target token share |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 7.00 | 41/48 | 32.80 | -8.06 | 9,834/10,551 | 1,052/1,656 | 4.117 | 10.10% |
| 7.12 | 35/48 | 34.01 | -9.26 | 9,123/10,710 | 1,074/1,692 | 3.855 | 10.13% |

Timely deliveries per second changed by -6.37% at the higher rate. Among 1,656 identical target offers, the higher rate gained 76 timely correct answers and lost 77. It also delivered 23 timely correct answers from 36 additional target offers. [Totals](conditions.csv) · [Paired changes by stream](shared-outcomes.csv) · [Per-question grades](targets.csv.gz)

![Background p95 across twelve consecutive intervals in each of four arrival excerpts](latency.png)

Only invocation timing comes from BurstGPT. Each excerpt was time-scaled and thinned to preserve the previous reference peak and mean. Shared requests retained their timestamps, prompts and decoding seeds. The MATH panels were disjoint within this experiment and reused earlier question banks. [Wang et al., BurstGPT, KDD 2025](https://doi.org/10.1145/3711896.3737413) · [Source data, CC BY 4.0](https://github.com/HPMLL/BurstGPT/tree/d895a53bb7b8ec137d0d2fe203b335835a78c10a) · [Individual source timestamps](source-arrivals.csv.gz) · [Measured rolling peaks](arrival-shapes.csv)

The generation counter met the ten-second active-pause criterion in 0/8 measurement windows. The longest observed stretch was 0.00 seconds. The monitor recorded 0 gaps longer than 2.5 seconds. [Generation counters](generation-progress.csv) · [Per-interval queue and latency measurements](intervals.csv)

## Reproduction

The independent audit regraded the generated answers and checked 24,609 original offers and 96 interval percentiles. [Individual request timings](request-timing.csv.gz) · [Per-run totals](cells.csv) · [Audit and raw-file hashes](verification.json)

Slurm recorded 1.55 L40S GPU-hours. [Job accounting](accounting.json)

All 209 CPU tests passed. [Test receipt](cpu-tests.xml)

The archived study JSON can be passed to `cluster/report_long_burst_capacity.py` to repeat the full audit. [Workload preparation](../../../cluster/long_burst_capacity.py) · [Workload verification](../../../cluster/verify_long_burst_inputs.py) · [Analysis](../../../cluster/report_long_burst_capacity.py) · [Previous midpoint study](../2026-12-05-capacity-confirmation/rate-refinement/README.md)
