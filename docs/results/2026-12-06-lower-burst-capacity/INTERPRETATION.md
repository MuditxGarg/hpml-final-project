# Which lower rates met the background deadline?

**The lower-rate study found no rate that passed both the original repetitions and held-out confirmation.**

## Exact repeats on the four original excerpts

Each cell gives the number of passing 50-second intervals and the worst background p95 measured from the original offer. Both rates ran on one physical L40S per excerpt and repetition. The repeat used identical trace bytes and reversed the rate order. [Registered design](design.md) · [Per-run measurements](cells.csv)

| Excerpt | 6.00, first | 6.00, repeat | 6.50, first | 6.50, repeat |
|---:|---:|---:|---:|---:|
| 1 | 12/12 (23.86 s) | 12/12 (23.35 s) | 11/12 (25.96 s) | 11/12 (25.73 s) |
| 2 | 12/12 (18.07 s) | 12/12 (17.76 s) | 12/12 (20.27 s) | 12/12 (19.58 s) |
| 3 | 12/12 (24.13 s) | 12/12 (24.54 s) | 10/12 (27.82 s) | 10/12 (27.20 s) |
| 4 | 12/12 (19.54 s) | 12/12 (19.51 s) | 12/12 (22.56 s) | 12/12 (22.88 s) |

At 6.00, the two repetitions passed 48/48 and 48/48. Timely deliveries averaged 3.781 and 3.773 per second.
At 6.50, the two repetitions passed 45/48 and 45/48. Timely deliveries averaged 4.020 and 4.014 per second.

A timely delivery is a background completion or a correct MATH answer within the deadline. All 48 original intervals had to pass twice to advance. [Condition totals and target outcomes](README.md) · [Interval latencies and engine queue time](intervals.csv)

## Four held-out arrival excerpts

Each rate that cleared screening ran once on each new excerpt. Within a rate, the complete sequence of MATH questions, background payloads and decoding seeds matched the corresponding original workload. The table also gives the highest number of actual mixed offers per second over any ten-second interval. [Frozen source arrivals](source-arrivals.csv.gz) · [Measured request timings](request-timing.csv.gz)

| Excerpt | Reference peak (requests/s) | Highest ten-second mixed rate (offers/s) | Passing intervals | Worst background p95 (s) |
|---:|---:|---:|---:|---:|
| 1 | 6.00 | 8.2 | 12/12 | 21.29 |
| 2 | 6.00 | 8.2 | 12/12 | 19.00 |
| 3 | 6.00 | 16.3 | 11/12 | 27.34 |
| 4 | 6.00 | 28.8 | 11/12 | 57.90 |

## Next experiment

Replay the held-out misses on fresh server starts and include a lower offered peak with the same workload composition. Establish a rate with margin across these burst patterns before using it as a controller baseline.

The audits checked 54,058 measured offers over 20 fresh server starts. All 213 CPU tests passed. [Measurement report](README.md) · [Decision](decision.json) · [Verification](verification.json) · [CPU tests](cpu-tests.xml)
