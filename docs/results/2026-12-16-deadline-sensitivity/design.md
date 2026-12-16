# Does a KV advantage persist between the two original deadlines?

This is a secondary analysis of the [whole-device rates](../2026-12-16-whole-gpu/README.md). Both endpoint results are known. The following rules precede the interior sweep. Keep every original decision and all original seed blocks. No deadline selected from the sweep will be used for a pass claim.

## Estimand

Vary only the scoring deadline from each study's tight target to its loose target. Freeze all measured answers, queue trajectories and durations. Count a correct answer for every deadline at or above its original latency. Keep failures in the offered workload. This exercise assumes deadlines are used for scoring without cancelling in-flight service. It says nothing about a server that changes decoding or admission with the deadline.

For each workload and policy, integrate across the entire interval with uniform weighting in seconds. The primary summary is average timely correct answers per whole GPU-second minus the highest average rate of a single fixed action under this distribution. A correct job finishing between the endpoints contributes the fraction of the interval at or above its latency. A second, stronger comparison allows the best fixed action to change at every deadline. Compute the fraction of the deadline range where an adaptive policy strictly wins against this envelope, as well as every contiguous winning interval. Include endpoint values separately. Never search for a new operational target.

## Evidence and checks

Use all multi-seed controller series in the whole-GPU audit that also have matched per-request latency files in the checkout. These are the two nonoverlapping 4080 constant-rate studies, the A6000 light-first and busy-first replays, and the A6000 absolute-ladder square wave. Include both adaptive variants on the latter. Include the light and busy pairs of reset episodes separately, never as continuous runs. The repeated A100 switch and the 4080 continuous replays lack individual timings here. For all 53 archived comparisons, give conservative bounds at any interior deadline from monotonicity alone, including whether a win can be ruled out without timestamps.

For the measured curves, check matched question IDs and duplicate keys, reproduce the tight, loose and eventual counts and the underlying whole-GPU durations. Use all exact latency breakpoints, including ties. Report the primary average rate contrast in each seed, the fraction of the range with a win in **all** seeds at the same deadline, and the middle 95% of all ordered resamples of the three seeds. Re-select the best single fixed action on each draw. The resampling unit is a complete serving seed, including both episodes in paired comparisons. These are small retrospective sensitivity checks. Do not interpret the fraction of deadlines or the resampling interval as a probability of winning a future replay.
