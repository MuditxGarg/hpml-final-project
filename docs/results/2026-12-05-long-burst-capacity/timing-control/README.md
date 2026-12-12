# Does within-interval burst timing account for the misses?

Two pairs replayed the 7.00 reference workload at 10% target work. Both arms served the same offers in the same order. Only their timing within each 50-second interval changed. The second excerpt was selected before observing its serving results. [Registered control](design.md) · [Original burst comparison](../README.md)

| Excerpt | Arrivals | Passing intervals | Worst p95 (s) | Timely background | Timely correct targets |
|---|---|---:|---:|---:|---:|
| 1 | Recorded | 8/12 | 29.54 | 2239/2637 | 257/414 |
| 1 | Even | 12/12 | 23.29 | 2637/2637 | 261/414 |
| 2 | Recorded | 12/12 | 23.48 | 2634/2634 | 280/414 |
| 2 | Even | 10/12 | 26.42 | 2451/2634 | 280/414 |

On excerpt 1, regular spacing cleared 4 interval misses and introduced 0. The registered timing-contribution rule was met.
On excerpt 2, regular spacing cleared 0 interval misses and introduced 2. The registered timing-contribution rule was not met.

Regular spacing changes when requests arrive from upstream. An admission controller would still be accountable for delay from the original offer. [Latency and engine queue time for each paired interval](paired-intervals.csv) · [Decision checks](decisions.csv) · [Raw timings](request-timing.csv.gz) · [Target grades](targets.csv.gz)

The audit checked 12,198 offers across four fresh L40S server starts. The ten-second active-generation pause criterion was met in 0/4 runs. [Audit](verification.json) · [Telemetry](generation-progress.csv) · [Code](../../../../cluster/burst_timing_control.py)

Slurm recorded 0.78 L40S GPU-hours. [Job accounting](accounting.json)
