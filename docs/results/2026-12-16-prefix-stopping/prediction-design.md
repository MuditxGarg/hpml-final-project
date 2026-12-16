# Learning a stop without requiring agreement

This second step follows the [archive bound](design.md). At all three checkpoints a perfect selector of correct early answers could save 35.71% of thinking. Beating direct answering on token efficiency additionally requires at least 1,169 wrong early returns in 6,400 offers when all three checks are charged. The choices below precede model fitting. They are exploratory. Nothing here changes the separate live experiment or uses any of its 100 confirmation questions.

## Policies

Read out an answer at 256, 512 and 1,024 thinking tokens whenever reasoning is still active. Only a nonempty answer may be returned early. The first accepted answer ends the request. Always include earlier readouts in the token bill, even empty ones. If no answer is accepted, pay for the final answer and the whole reasoning stream. No deliberate omissions or restarts. Use the original grades, lengths and normalized keys.

The primary score estimates the net accuracy cost of stopping per thousand remaining thinking tokens. Fit a separate three-class logistic regression at each checkpoint. Predict whether continuing would fix an error, leave the grade unchanged, or spoil a correct answer. Subtract the predicted probability of spoilage from the predicted probability of correction. Divide by a ridge estimate of remaining thinking tokens in thousands, clipped to the interval from 0.1 to the physical maximum remaining. Lower scores stop first. As a control, use one minus the predicted probability the current answer is correct, from binary logistic regression, with no cost denominator.

Use prompt length, the current normalized key, character form and lengths, the lengths of earlier keys and readouts, and agreement indicators available by the decision. Include the pinned layer-28 prompt representation in the primary model. Compare with the same features without the representation. Numerical features are log scaled where appropriate. Standardize the representation on training questions only, then divide by the square root of its width. Fit logistic regression with L2 penalty and C of 1, and ridge with penalty 1. No difficulty labels, future readouts, final lengths, grades or other samples of a test question are input features. A checkpoint's training examples include every eligible path at that point, even if a fitted policy might exit earlier.

## Selection and evaluation

Use the same 400 questions, ordering and five shuffled outer folds as [the allocation study](../2026-12-16-allocation/design.md). Inside each training set produce three-fold out-of-sample predictions grouped by question with seed 20261229 plus the outer fold. For each feature set and score, evaluate every distinct inner score as a shared upper acceptance limit, plus never stopping. Handle equal scores together. Evaluate actual first exits at each limit.

- The primary operating point maximizes accuracy at or above 25% thinking savings. Prefer greater savings in a tie. Report infeasible training folds.
- The quality operating point maximizes thinking savings within a one-point net loss on inner predictions. Break ties by accuracy. For any remaining tie choose the lower threshold.

Refit on the outer training set and use the selected thresholds without any test-side quota. Report both arms for each model. Include full thinking, one direct answer, unconditional first nonempty answer and previous adjacent agreement controls. Charge all probes to the adaptive arms. For each report net and gross accuracy changes, thinking and total token savings, stop counts, wrong early returns, and correct per 1,000 generated tokens. Quantify the efficiency difference from direct and the accuracy difference from full with 10,000 paired question resamples, seed 20261230. Intervals hold fits fixed. Archive the scores used for the decisions. Independently reconstruct the choices and costs from the original labels.

Evaluate the original CPU screen of point thinking savings at least 25% and lower 95% accuracy difference at least −2 points. Separately require a positive lower 95% efficiency advantage over direct for the extra token-efficiency screen. Neither is a substitute for a live whole-GPU test. If the primary screen fails, keep further work on these predictors off the GPU.
