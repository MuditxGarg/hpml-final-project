# Can arrival times identify an unsafe burst before serving it?

**A simple backlog estimate flagged all four unsafe transfer schedules and cleared all four safe ones.** It located all five missed intervals, with one false alarm among 91 passing intervals. The busiest ten seconds predicted latency more accurately on average, and one of four refits missed an unsafe schedule. The backlog estimate therefore missed our [full screening criteria](design.md). Do not use it to certify capacity.

![Measured and predicted p95 latency on the fourth transfer excerpt. The ten-second peak and backlog both locate a spike that the 50-second average misses.](bursts.svg)

These are retrospective, arrival-only calculations on the published single-L40S studies. The 52 cells contain 132,463 measured offers. We reconstructed 624 background latency checks, then collapsed exact repetitions into 336 distinct workload intervals in 28 schedules. The same arrival excerpt appears at multiple rates. There are four original excerpts and only four transfer excerpts. No two-replica outcome or reserved validation window informed the models.

## What the models saw

Every scheduled offer adds one unit of work. Between arrivals the model subtracts a fixed service rate, stopping at zero. Simultaneous offers enter together. Record remaining work divided by the service rate at each background arrival and take its 95th percentile in the 50-second interval. This is a proxy for outstanding work. It never reads measured token counts, completions, grades or server telemetry. The warm-up is absent from the published request extracts, so the initial backlog is zero.

Holding out one original excerpt at a time selected a drain of 6.5 mixed requests per second. The fitted background p95 in seconds was 12.66 + 0.929 × the backlog proxy. The drain is a fitted model parameter, not a measured capacity. The four other models use the same linear calibration. One clears the backlog at each interval boundary. Another takes the highest mixed offer rate in any trailing ten seconds ending at an arrival in the interval. Two others use the interval mean offer rate or the nominal reference peak.

The **training data** comprise the [December 5](../2026-12-05-long-burst-capacity/INTERPRETATION.md) and [December 6](../2026-12-06-lower-burst-capacity/INTERPRETATION.md) original excerpts at 6.00, 6.50, 7.00 and 7.12. The **transfer data** use the other four December 6 excerpts at 6.00 and [December 7](../2026-12-07-burst-margin/README.md) repeats on excerpts 3 and 4, including 5.50 and 5.00. We added the exact mixed 2,048-token repeats at 5.00 from [December 9](../2026-12-09-burst-interference/README.md). Those outcomes had already been published when the analysis began.

An initial input check rejected shared request IDs. The [trace builder](../../../cluster/lower_burst_capacity.py) deliberately preserves payload identity across different arrival clocks. The corrected check verifies all eight disjoint 4,096-row source windows, matches each recorded offer to its arrival time and interval on the appropriate clock, and requires exact event lists within repeats. No training and transfer schedules share source rows. The reused payloads limit claims about other request mixes.

## What failed on the transfer schedules?

A schedule is unsafe if any one of its twelve intervals exceeded 24.746 seconds in any repetition. The regression target is the mean of repeated p95 measurements for that schedule and interval. The forecast raises an alert above the same deadline. All counts below use the eight transfer schedules and 96 distinct intervals.

| Forecast | Mean absolute error, s | Largest underprediction, s | Missed failures / 5 | False alarms / 91 | Unsafe schedules missed / 4 | Safe schedules flagged / 4 |
|---|---:|---:|---:|---:|---:|---:|
| Backlog carried across intervals | 2.13 | 4.60 | 0 | 1 | 0 | 0 |
| Backlog reset every 50 s | 2.75 | 5.92 | 0 | 4 | 0 | 2 |
| Busiest ten seconds | 1.69 | 6.66 | 0 | 4 | 0 | 2 |
| 50-second mean | 3.96 | 36.52 | 5 | 0 | 4 | 0 |
| Nominal rate | 3.96 | 43.33 | 5 | 0 | 4 | 0 |

Every failed interval is listed below. The only backlog false alarm occurred just after the largest burst, in interval 11 of excerpt 4 at 6.00. Its measured mean p95 was 19.85 seconds and the forecast was 24.97.

| Excerpt | Reference rate | Interval | Failed / repeats | Measured range, s | Backlog forecast, s | Ten-second forecast, s |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 6.00 | 1 | 3 / 3 | 27.31–27.72 | 26.34 | 33.94 |
| 4 | 5.00 | 10 | 4 / 4 | 45.15–45.95 | 48.19 | 48.34 |
| 4 | 5.50 | 10 | 2 / 2 | 51.24–51.74 | 53.48 | 52.82 |
| 4 | 6.00 | 9 | 1 / 3 | 24.25–25.16 | 26.18 | 33.56 |
| 4 | 6.00 | 10 | 3 / 3 | 57.90–58.91 | 58.64 | 57.31 |

## Why the result needs caution

- The danger in excerpt 4 is narrow. At the 5.00 reference peak, the busiest ten seconds contained 240 mixed offers, or 24/s. A 50-second aggregate hid the peak. The backlog model's closest clear decision was excerpt 3 at 5.50, just 0.26 seconds below the deadline.
- The conservative variant alerts at the smallest score on any failed training interval. It missed no unsafe transfer schedule but flagged two safe schedules and five safe intervals. The analogous ten-second rule flagged all eight schedules. [All rule comparisons](results.json)
- On the original schedules, nested cross-validation of the primary rule missed six of 23 failed intervals and two of ten unsafe schedules. A post-fit [sensitivity check](sensitivity.csv) applied each of the four training folds to transfer unchanged. Omitting original excerpt 2 missed the unsafe 6.00 replay on excerpt 3. Omitting original excerpt 1 flagged two additional safe schedules. The other two refits classified all eight schedules correctly. We kept the originally specified model.
- The shorter MATH cap and background-only stress checks each contributed another 24 intervals. The primary proxy located the one failed interval in each without false alarms. Because it sees only arrivals, it predicts the same values for both MATH caps at identical offers. It cannot estimate a cap intervention, the effect of a replica, or a runtime scaling policy.

**Use the two short-window signals to choose stressful replay examples.** A fitted threshold trained on these four original excerpts is too fragile to waive a live validation. The registered replica comparison and its independent follow-up criteria remain unchanged.

## Reproduce on CPU

Run with Python 3.9 and the standard library from the repository root. Use a fresh directory. The independent check uses cumulative net-arrival minima for outstanding work and binary search for ten-second counts. It reconstructs interval means and forecasts, then applies the four stored fits to the transfer cohort.

~~~sh
dir=docs/results/2026-12-16-burst-preflight
out=evaluation-results/burst-preflight
python3.9 cluster/burst_preflight.py --output "$out"
python3.9 "$dir/verify.py" "$out/sensitivity.csv"
python3.9 "$dir/plot.py" "$out/bursts.svg"
for file in results.json intervals.csv sensitivity.csv bursts.svg
do
  cmp "$out/$file" "$dir/$file"
done
~~~

CPU job `14456799` produced the estimates. Job `14456814` independently checked the five forecasts and alerts, computed the training sensitivity, and ran the five tests. [Estimator](../../../cluster/burst_preflight.py) · [Per-interval predictions](intervals.csv) · [Independent calculations](verify.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_burst_preflight.py)
