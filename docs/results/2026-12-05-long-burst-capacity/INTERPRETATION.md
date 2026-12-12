# How bursty arrivals changed L40S serving capacity

**Both tested rates missed the 24.75-second background p95 deadline on every excerpt.** The registered rule required all 48 fixed 50-second intervals to pass at a rate. At 10% target work, 7.00 passed 41/48 and 7.12 passed 35/48. Both had passed all 16 intervals in the matched square-wave study. These are reference peaks before MATH substitution. The corresponding ten-minute reference averages were 4.71 and 4.79 requests/s. [Registered results](README.md) · [Square-wave comparison](../2026-12-05-capacity-confirmation/rate-refinement/README.md)

| Reference peak (requests/s) | Passing intervals by excerpt, out of 12 each | Worst background p95 | Timely background | Timely correct MATH answers | Timely deliveries/s |
|---:|---|---:|---:|---:|---:|
| 7.00 | 9, 11, 10, 11 | 32.80 s | 9,834 / 10,551 | 1,052 / 1,656 | 4.117 |
| 7.12 | 8, 8, 10, 9 | 34.01 s | 9,123 / 10,710 | 1,074 / 1,692 | 3.855 |

Every request at 7.00 retained its arrival time, payload and decoding seed at 7.12. Among the 10,551 shared background requests, 849 changed from timely to late at the higher rate and zero changed from late to timely. The higher rate delivered 138 of its 159 additional background requests on time. Among shared MATH questions it gained 76 timely correct answers and lost 77. The 36 extra questions contributed 23 timely correct answers. Overall, timely deliveries per second fell 6.37%. [Paired outcomes](shared-outcomes.csv) · [Run totals](conditions.csv)

Both rates had their worst interval 100–150 seconds into excerpt three. Background requests spent 12.33 seconds at p95 in the engine queue at 7.00 and 13.56 seconds at 7.12. Client dispatch delay was below one millisecond at p95 in both runs. Generation kept advancing in all eight measured runs, with no ten-second active pause or sampling gap over 2.5 seconds. [Interval measurements](intervals.csv) · [Generation counters](generation-progress.csv) · [Latency plot](latency.png)

## What changed when arrivals were evenly spaced

At 7.00 requests/s, we replayed two excerpts with the same requests, in the same order, and the same count in every 50-second interval. Each excerpt ran twice on one L40S. For one run we kept its recorded arrival times. For the other we spread the arrivals evenly within each interval. We selected excerpt one after its initial miss and excerpt two before seeing its results. [Timing-control design](timing-control/design.md) · [Measured results](timing-control/README.md)

| Excerpt | Recorded intervals passing | Evenly spaced intervals passing | Recorded worst p95 | Evenly spaced worst p95 |
|---|---:|---:|---:|---:|
| 1 | 8/12 | 12/12 | 29.54 s | 23.29 s |
| 2 | 12/12 | 10/12 | 23.48 s | 26.42 s |

On excerpt one, regular spacing cleared all four misses. In the worst interval, engine queue time at p95 fell from 8.85 to 2.64 seconds. On excerpt two, regular spacing introduced two misses. The recorded workload on excerpt two also crossed the cutoff between fresh starts, from 11/12 passing in the main comparison to 12/12 in this replay. These results support repeating near-threshold measurements and show that regular spacing has different effects across the two traffic patterns. [Paired interval and queue measurements](timing-control/paired-intervals.csv) · [Main run totals](cells.csv)

Spacing the arrivals evenly moved 1,504 of 3,051 offers earlier on excerpt one and 1,293 of 3,048 earlier on excerpt two. The largest advances were 13.81 and 13.28 seconds. A server evaluating an admission policy must measure any waiting from the user's original offer. [Original offer times](source-arrivals.csv.gz) · [Timing-control offers](timing-control/request-timing.csv.gz)

## Sensitivity to the interval boundaries

We also moved the start of the 50-second window one second at a time. The deadline was exceeded at 378 of 2,204 starts at 7.00 and 643 of 2,204 at 7.12. The higher rate missed more starts on each excerpt. The worst p95s were 32.82 and 34.06 seconds. Adjacent windows share 49 seconds of offers, so the counts describe sensitivity to alignment. We chose this check after seeing the first baseline run. [Analysis plan](secondary-plan.json) · [Per-excerpt totals](window-sensitivity.csv) · [All window starts](rolling-windows.csv.gz) · [Analysis code](../../../cluster/analyze_burst_windows.py)

The four ten-minute excerpts used time-scaled timestamps from separate parts of BurstGPT, selected without seeing serving outcomes. The model, MATH questions and background payloads came from our L40S benchmark. The four question panels were disjoint within the study and reused earlier question banks. These results cover immediate admission at 10% target work on these excerpts. [Workload design and trace attribution](design.md) · [Measured arrival rates](arrival-shapes.csv)

## Next experiment

The follow-up tests **6.00 and 6.50 reference requests/s** with immediate admission on the same four excerpts. These rates are about 14% and 7% below the baseline that missed on every excerpt. The workload retains the bursts, the 10% target-work share and the timestamps of shared requests. Each rate repeats on fresh server starts against the same 24.75-second deadline. A rate passing all 48 intervals twice advances to four new excerpts. [Lower-rate study design](../2026-12-06-lower-burst-capacity/design.md)

Across the rate comparison and timing control, the audits checked 36,807 measured offers and 144 interval p95s across 12 fresh server starts. The full CPU suite passed all 210 tests with the timing-control checks included. [Rate audit](verification.json) · [Timing-control audit](timing-control/verification.json) · [CPU tests](timing-control/cpu-tests.xml)
