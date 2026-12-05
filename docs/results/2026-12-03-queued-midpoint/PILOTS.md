# Background-only qualification on the L40S

The calibrated background rates were 3.0 requests/s at light load and 5.5 at contention. The idle p95 was 6.19 seconds. The highest attempted rung, 6.0 requests/s, had a p95 of 28.75 seconds and a growing backlog.

| Pressure multiplier | Pilot | High-quarter rates (req/s) | Recovery rate (req/s) | High-quarter waiting fractions | Longest continuous waits (s) | Completed / offered | Background p95 misses | Passed |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1.30 | 20261291 | 7.16 | 2.76 | 38 / 52% | 8.1 / 10.1 | 992/992 | 3/4 | No |
| 1.45 | 20261291 | 7.98 | 2.76 | 56 / 66% | 16.1 / 24.2 | 1074/1074 | 4/4 | Yes |
| 1.45 | 20261292 | 7.98 | 2.76 | 74 / 74% | 36.3 / 30.2 | 1074/1074 | 4/4 | Yes |

The first waveform missed the 12-second continuous-wait criterion. Both pilots at 1.45 times the contended rate passed the queue-coverage, delivery and final-recovery checks. A completed request can still miss its latency deadline. Each cell uses 45 seconds of light warm-up followed by four 50-second quarters alternating between pressure and recovery.

[Quarter-level metrics](pilot-quarters.csv) · [Derived layout hashes](active-layouts.json) · [Frozen rules](design.md)
