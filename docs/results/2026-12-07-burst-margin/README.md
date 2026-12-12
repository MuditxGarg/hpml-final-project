# Burst capacity at lower reference loads

The study finished without a confirmed rate under the registered deadline.

| Stage | Peak requests/s | Intervals passed | Worst p95 (s) | Margin (s) | Timely background | Timely correct MATH | Timely deliveries/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| screen | 6.00 | 43/48 | 58.91 | -34.17 | 8391/9052 | 902/1420 | 3.538 |
| screen | 5.50 | 46/48 | 51.74 | -27.00 | 7799/8296 | 821/1300 | 3.283 |
| repeat500 | 5.00 | 46/48 | 45.50 | -20.76 | 7156/7544 | 752/1184 | 3.019 |

The audit covers 12 fresh server starts and 28,796 measured offers. All 213 CPU tests passed. The 5.00 rate was evaluated on previously seen workloads. [Design](design.md) · [Per-run measurements](cells.csv) · [Interval and queue timings](intervals.csv) · [Decisions](decision.json)

One additional GPU attempt (14308645) reached its wall limit before it saved request timings. The same frozen trace completed under job 14319530. Slurm recorded 13 server attempts including the interrupted run. [Recovery and allocation records](timeout-recovery.json)
