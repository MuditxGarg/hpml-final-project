# How much does adding targets affect background service?

This secondary analysis was specified during idle-reference calibration, before target serving. Use the matched background-only cell to distinguish pressure already present in the background workload from additional delay after admitting targets.

For each pair of conditions, count pressure and recovery quarters separately where both pass the loose background p95 deadline, only the first passes, only the second passes, or both miss. Compare all four target strategies with the background control, then fixed 1,536 with standard 2,048 and queue-aware with load-blind. Hold the background offers and payloads fixed within each compared quarter. A missing or infinite p95 misses the deadline.

Within each seed and phase type, average the two paired quarter p95 differences. Report the mean across seeds and a 95% interval from 10,000 paired block resamples using seed 20261234. If either paired tail is unavailable, report the unbounded comparisons and withhold the affected tail estimate. Also compute the change in the fraction of background offers delivered by the loose deadline, pooling the matched numerators and denominators for each resample. These descriptive comparisons explain background service and do not affect the frozen budget-selection criteria.
