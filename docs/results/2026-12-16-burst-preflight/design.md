# Can the arrival schedule identify unsafe burst intervals before a replay?

This retrospective CPU experiment uses only published single-L40S measurements. The aggregate outcomes and the ten-second spike crossing the boundary of interval 10 in the difficult fourth transfer excerpt are known. The model and comparisons here precede fitting. Do not use any output from the replica jobs, or inspect any of the four additional reserved replica-validation windows. No experiment here can replace the registered two-replica comparison.

## Scope and grouping

Use the four original 600-second arrival excerpts from December 5 and 6, with reference peaks of 6.00, 6.50, 7.00 and 7.12, to fit and cross-validate. Evaluate on the other four previously published arrival excerpts from December 6, augmented with December 7 repetitions at 6.00, 5.50 and 5.00 where available. Combine exact 5.00 mixed 2,048-token repeats from December 9 with their counterparts. Separately report December 9 stress checks with the 1,536-token MATH cap and with all MATH removed. No tuning on these transfer or stress checks.

Reconstruct the twelve 50-second background p95s in each complete cell using nearest ranks and the original offer clock. Verify each against its source table and 24.74587801564485-second criterion. Require identical event IDs, arrival times and stream identity across repetitions grouped under one schedule. Give each distinct combination of arrival excerpt, rate, workload and interval one row, using the mean of measured p95s for regression. For the alert task, flag an actual failure if any repetition exceeded the deadline. Retain repetition counts and extrema so isolated and repeated misses are distinguishable. Treat each full 600-second schedule as unsafe if any of its intervals failed. There are only four original and four transfer excerpts. Repeated intervals and rates are dependent.

## Arrival-only forecasts

Use no observed output lengths, logits, correctness, service times, power, cache readings or queue metrics to construct the inputs. Reset at the start of measurement. Ignore warm-up arrivals, which are absent from the timing extracts. A fluid queue with constant drain μ counts all mixed requests as one unit. Process the offered times in order, crediting the intervening service and adding one unit per offer. Include simultaneous offers together before reading the backlog. At each background arrival, the queue proxy is work remaining divided by μ. The interval score is its nearest-rank 95th percentile. The primary version carries work across interval boundaries. Use a separate version that clears at every boundary as a diagnostic. Compare with three simpler scores.

- Scheduled reference peak, constant over the run.
- Mixed arrival count in the current interval divided by 50.
- Highest number of mixed arrivals in a trailing ten-second window ending at an offer in the interval, divided by ten. Use an open left and closed right endpoint.

For each score predict the mean interval p95 in seconds by nonnegative-slope ordinary least squares with an intercept. For the primary backlog proxy choose μ from 3.0 to 10.0 mixed requests per second in 0.25 increments by lowest leave-one-original-excerpt-out mean absolute error, preferring smaller μ in a tie. Reuse that μ for the reset diagnostic. For training-side performance, nest the rate choice within the remaining excerpts of each outer split. For transfer use all original excerpts for calibration. Never split a replay or different rates of the same excerpt across folds.

## What would count as useful?

The primary alert is a predicted p95 above the registered deadline. Report interval error, worst underprediction, false negatives, false positives and whole-schedule errors. Separately assess a conservative alert at or above the smallest score observed on any failed interval in training. Its higher false-alarm risk should remain visible. Compare with the ten-second peak rule on the same data. For a preflight rule to merit further validation it should miss no unsafe transfer schedule, preserve at least one safe schedule, and reduce interval mean absolute error compared with the ten-second peak. Report the primary and conservative results separately and show every failed transfer interval. Do not infer a calibrated autoscaler, failure probability, or a safe rate for unseen traces. Future offers are available only for a planned replay.
