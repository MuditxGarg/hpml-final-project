# A midpoint cap and queue feedback under measured congestion

The previous A6000 study found a 7.2% increase in timely correct answers per attributed GPU-second for a 1,536-token cap, with a 95% interval of +1.4% to +13.4%. Its six excerpts produced zero preemptions and met every background deadline. This experiment asks whether that cap preserves accuracy and improves efficiency when requests actually queue. It also tests whether a router can improve on random assignment at exactly the same cap frequency. [Previous decision](../2026-12-02-cap-ablation-a6000/PROJECT-DECISION.md)

## Questions and inference

Sample 480 distinct problems proportionally by difficulty from the original MATH test IDs in the PRM800K development split. Exclude every MATH-500 identifier and normalized problem text and deduplicate the eligible texts. Use seed 20261231. Balance difficulty across ten equal panels of 48 and assign one panel to each serving seed. Each question receives the same generation seed, prompt and arrival slot in every target condition of its panel. The cohort is new to the project's serving and offline studies. The model's pretraining data are unknown. Archive question IDs, gold hashes, source checksums and prompt-template checks. [PRM800K source](https://github.com/openai/prm800k) · [Original MATH benchmark](https://github.com/hendrycks/math)

Use the pinned Qwen3-1.7B checkpoint, BF16, the existing direct-answer prompt and one RTX A6000 with 55,664 KV-cache tokens. Keep the existing 2× and 4× idle-p95 deadlines, one-second telemetry and ten-percent mean-power comparison tolerance as configured by the serving harness. The loose deadline is primary. Score every target offer and charge every returned generation token.

## Establishing genuine queue pressure

Run fresh sustained calibration to identify the light and contended baseline background rates. Each qualification or measurement cell starts with 45 seconds at light load. The measurement has four equal quarters in the order pressure, recovery, pressure, recovery. Recovery offers half the calibrated contended rate. The pressure-rate candidates are 1.30, 1.45, 1.60 and 1.75 times the contended rate. Each quarter has a fixed background count and seeded uniform arrival offsets. Distribute twelve target slots through each quarter using seeded jitter. The full measurement duration gives an average target rate of 6% of the calibrated contended rate. All conditions replay exactly the same arrival times, synthetic background prompts and sampled empirical background lengths.

Before offering any target, qualify the lowest pressure multiplier that passes on two separate background-only layouts. Each pilot must have a high quarter with a positive server waiting gauge in at least 50% of samples and a continuous positive span of at least 12 seconds. Require coverage of at least 85% of the expected one-second readings per quarter, at least 99% of background requests completed, no client drops and a zero waiting gauge in the last ten seconds of the final recovery. Break a positive span across a telemetry gap longer than 2.5 seconds. Archive all attempted levels. End serving if none qualifies. Confirm exposure separately in the measured controls and standard cells. At least eight of ten blocks in each must meet the same high-quarter queue criterion for a full congestion claim.

## Five matched conditions

- Background control omits targets.
- Standard direct generation allows 2,048 tokens. Fixed midpoint allows 1,536 tokens. Both stop at natural EOS.
- The queue-aware router chooses the midpoint when the latest server sample shows a waiting request, or when the sample is stale or unavailable. Otherwise it prefers standard. Each block has a cap quota of 16 of 48 target offers. When either budget's quota is exhausted the router assigns the remaining budget. Record every decision and whether the quota overrode its preference.
- The load-blind comparator caps exactly 16 of the same 48 questions, selected by ranking a seeded hash of their IDs before serving. It reads no queue information. The quota is an experimental control for action share.

Use ten balanced crossover orders. Each condition occupies each position twice, and each ordered pair of distinct conditions occurs twice as consecutive cells. The complete study has 50 cells, 1,920 scored target offers and 200 background-p95 interval checks. Only complete matched blocks enter the estimates.

## Decision and accounting

The sole primary comparison is fixed midpoint against standard. Require the lower end of a paired 95% interval to exceed a 5% efficiency gain and the lower accuracy bound to reach −5 percentage points, with all 40 candidate background intervals within the loose deadline, clean power comparisons, verified congestion and all blocks complete. These are research decision margins. Resample questions within panels with 10,000 paired draws (seed 20261232). Efficiency is timely correct targets per GPU wall-second apportioned by generated-token share. Report whole-cell goodput, measured background p95, queue time series, preemptions, tight and eventual correctness, and token savings. For whole-cell goodput resample matched blocks together and report the ten block results.

The live queue-aware versus equal-share blind comparison is secondary. Report its paired accuracy, efficiency and whole-cell goodput intervals, actual assignment shares, quota overrides and association with the live queue. Compare both with the fixed strategies. The intervals condition on these workload shapes and hardware. Retain partial results and mark unmet exposure or service criteria explicitly. The six-hour work window ends at 16:10 UTC on December 3. Reserve time at the end for GPU release and CPU reporting.
