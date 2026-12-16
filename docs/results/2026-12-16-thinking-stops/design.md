# Can we tell when an early answer will be corrected?

This is an exploratory CPU study on previously examined Qwen3-1.7B MATH-500 labels. The first screen already showed that two adjacent matching answers saved 43.2% of thinking tokens and lost 17.0 accuracy points. The following choices were written before fitting the risk models.

## Decisions and costs

Use all 16 traces of each of 500 questions in `rollouts_v2`. Compare with the natural end or 2,048 thinking tokens, whichever comes first. The archive contains greedy answers prompted from the same reasoning prefix at 256, 512 and 1,024 tokens. An unfinished trace can return the current answer at 512 or 1,024 when its nonempty normalized answer matches the preceding one. A rejected 512 match may be reconsidered at 1,024. If reasoning ends by a checkpoint, use the natural answer once. Retain missing answers and the original symbolic grades.

Charge all reasoning tokens used and every forced answer actually requested, including checks that led to continuation. At an early exit reuse that answer. Include the natural or final answer exactly once on fallback. Savings use pooled thinking tokens against full depth. Also report all generated tokens and correct answers per 1,000 generated tokens. This assumes probes can branch off the original reasoning trajectory. Repeated prefill, scheduling, cancellation, queueing and probe latency need live measurement.

## Prediction and selection

At each agreement separately, predict the risk that the current answer is wrong and the full-depth answer is correct. Fit L2 logistic regression with C = 1 using the prompt token count and prefix-only features of the forced answers (key, form, length, generation lengths and agreement history). In a secondary comparison add the archived layer-28 prompt vector standardized on training questions and divided by the square root of its width. Use the [December 2 feature manifest](../2026-12-02-probe-evaluation/feature-manifest.json). Exclude future reasoning lengths, later predictions, question IDs, golds, grades, difficulty labels and information from other traces of the same test question from prediction.

Use the project's five outer folds on sorted question IDs with seed 20261112. Within each training set, use three question folds with seed 20261112 plus the zero-based outer fold. Fit sigmoid calibration on the inner out-of-fold decision scores. Search paired risk limits from 0 to 1 in steps of 0.01 on the training side, replaying first exits. A limit of zero disables the exit. Use two operating points.

- **Savings target** maximizes accuracy with at least 25% thinking savings. Break ties by greater savings.
- **Quality target** maximizes thinking savings within a one-point training accuracy loss, leaving a point of headroom for uncertainty. Break ties by higher accuracy.

For residual ties use the lower 512 limit, then the lower 1,024 limit. Freeze limits and calibration before scoring each test fold. Report discrimination and Brier scores on all eligible agreements, including the later checkpoint when an earlier exit was possible. Compare with the checkpoint-specific training prevalence. Also measure unconditional agreement rules and an outcome-informed bound on this grid. The bound can use future grades and lengths and serves only to check feasibility.

## Decision

Pair by question, keeping 16 traces together in 10,000 percentile bootstrap draws with seed 20261216. The intervals condition on the fitted policies and archived samples. Report gains and losses versus full depth. An operating point warrants further consideration only if it saves at least 25% of thinking tokens, its paired lower 95% accuracy bound is at least −2 percentage points versus full depth, and its correct answers per generated token at least match one direct answer capped at 2,048. The last condition is a screen for competitiveness. The direct samples come from a separate generation run and are paired at question level.

These thresholds describe two possible levels of stopping aggressiveness. The archive has no concurrent load signal. A live claim would additionally require measured correct on-time answers per GPU-second against every fixed action and a load-blind version of the same stopping policy under matched changing load.
