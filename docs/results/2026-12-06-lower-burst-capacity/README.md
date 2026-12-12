# Lower L40S serving rates under bursty arrivals

Every rate that passed the two original repetitions missed at least one background deadline on the held-out excerpts.

All runs used immediate admission and 10% planned MATH work. Each reference peak is the busiest fixed 50-second background-equivalent interval before MATH substitution. The reference means were 4.04 and 4.37 requests/s at peaks of 6.00 and 6.50. Each row below covers four ten-minute excerpts. [Registered design](design.md) · [Workload and orders](protocol.json) · [Input checks](input-check.json)

| Excerpts | Repetition | Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Deadline margin (s) | Timely background | Timely correct MATH | Timely deliveries/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 1 | 6.00 | 48/48 | 24.13 | +0.62 | 9,042/9,044 | 929/1,420 | 3.781 |
| Original | 1 | 6.50 | 45/48 | 27.82 | -3.07 | 9,615/9,797 | 1,014/1,536 | 4.020 |
| Original | 2 | 6.00 | 48/48 | 24.54 | +0.21 | 9,040/9,044 | 919/1,420 | 3.773 |
| Original | 2 | 6.50 | 45/48 | 27.20 | -2.45 | 9,628/9,797 | 980/1,536 | 4.014 |
| Held-out | 1 | 6.00 | 46/48 | 57.90 | -33.15 | 8,717/9,044 | 927/1,420 | 3.660 |

![Worst interval p95 in each excerpt and repetition against the background deadline](capacity.png)

The repeated original runs used identical trace files and reversed the rate order. The held-out traces were selected and frozen before serving began. Each held-out workload reused the full ordered payload sequence from its corresponding original rate and changed its arrival times. [Source arrivals](source-arrivals.csv.gz) · [Wang et al., BurstGPT dataset, CC BY 4.0](https://github.com/HPMLL/BurstGPT/tree/d895a53bb7b8ec137d0d2fe203b335835a78c10a)

The audit verified 54,058 measured offers and 240 original-offer interval p95s over 20 fresh server starts. The generation counter met the ten-second active-pause criterion in 0 runs. Telemetry had 0 sampling gaps longer than 2.5 seconds. [Per-run totals](cells.csv) · [Interval latency and queue time](intervals.csv) · [Generation counters](generation-progress.csv)

All 213 CPU tests passed. The GPU allocations used 3.90 L40S GPU-hours. [CPU tests](cpu-tests.xml) · [Slurm accounting](accounting.json) · [Audit and raw file hashes](verification.json)

Recompute interval results from the recorded request timings, including dispatch delay and any failed background offers. The archive preserves raw answer text for regrading. [Request timings](request-timing.csv.gz) · [Target grades](targets.csv.gz) · [Condition totals](conditions.csv) · [Decision](decision.json)

[Prior 7.00 and 7.12 results](../2026-12-05-long-burst-capacity/INTERPRETATION.md) · [Workload generation](../../../cluster/lower_burst_capacity.py) · [Independent input check](../../../cluster/verify_lower_burst_inputs.py) · [Report code](../../../cluster/report_lower_burst_capacity.py)
