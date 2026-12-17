# When does agreeing with an earlier answer justify stopping?

**None of the four learned policies qualified for live testing.** The policy that met the accuracy requirement saved 4.03% of thinking tokens and 2.39% of all generated tokens. At the 25% savings target, the two models lost 7.55 and 6.33 percentage points of accuracy. The study reused 8,000 traces across 500 questions on CPU. [Decision criteria](design.md) · [Results](results.json)

| Strategy | Correct / 8,000 | Thinking saved | Accuracy difference from full thinking, points (paired 95% interval) | Correct per 1,000 generated tokens |
|---|---:|---:|---:|---:|
| Full thinking | 6,130 | 0% | Reference | 0.448 |
| One direct answer | 5,749 | — | −4.76 [−6.93, −2.69] | 0.989 |
| First adjacent agreement | 4,767 | 43.19% | −17.04 [−19.40, −14.79] | 0.599 |
| Agreement at 512 and 1,024 | 5,712 | 20.16% | −5.23 [−6.40, −4.09] | 0.513 |
| All three agree | 5,819 | 13.22% | −3.89 [−4.93, −2.90] | 0.481 |
| Prefix model, savings target | 5,526 | 25.71% | −7.55 [−8.98, −6.19] | 0.533 |
| Prefix model, quality target | 6,031 | 4.03% | −1.24 [−1.84, −0.71] | 0.451 |
| With prompt features, savings target | 5,624 | 24.97% | −6.33 [−7.66, −5.06] | 0.537 |
| With prompt features, quality target | 6,023 | 6.13% | −1.34 [−2.025, −0.76] | 0.461 |

The training folds set separate risk limits at 512 and 1,024 tokens. Savings and accuracy in the table come from held-out questions. The 25% thinking target applies to the point estimate. The two-point accuracy margin applies to the lower confidence bound. The augmented quality policy narrowly missed that margin. The savings policies lost 632 and 538 answers that full thinking got right and gained 28 and 32 respectively.

## Can the model predict a correction?

At 512 tokens, continued thinking corrected **1,299 of 4,032** matching answers. At 1,024 it corrected **452 of 3,595**. Adding prompt features improved the ranking of these cases, especially early in the trace. An AUROC of 0.5 represents chance ranking. Lower Brier scores indicate more accurate probabilities. The constant predictor uses the training correction rate for each checkpoint.

| Checkpoint | Prefix AUROC | With prompt AUROC | Constant Brier | Prefix Brier | With prompt Brier |
|---|---:|---:|---:|---:|---:|
| 512 | 0.575 | 0.702 | 0.219 | 0.216 | 0.194 |
| 1,024 | 0.561 | 0.628 | 0.110 | 0.109 | 0.107 |

For an exploratory comparison at the same expected thinking cost, randomly use the first adjacent agreement on 20.85% of traces and the later pair on the rest. Interpolating their measured savings to 24.97% gives 68.94% expected accuracy. The augmented savings policy reached 70.30%, a 1.36-point advantage over this mixture. Full thinking reached 76.63%.

## What if half the requests arrive under pressure?

In every fold the savings policy accepted at least as much risk at both checkpoints as the quality policy. As an exploratory sensitivity check, give each trace equal weight under the quality policy for light traffic and the savings policy for busy traffic. Averaging the two policies' counts gives **14.87% thinking savings and −4.39 accuracy points** for the prefix model and **15.55% and −3.83 points** with prompt features. This calculation assigns pressure independently of the question and holds it fixed during each request. It cannot measure the effect of serving decisions on the queue.

## How far could better prediction go?

Even with the benefit of hindsight, at most 6,183 traces have a correct answer at an allowed exit or at full depth. Taking the earliest legal exit on every trace requires at least 7,732,491 thinking tokens. Dividing those two favorable bounds and charging zero for answer probes gives a ceiling of **0.800 correct answers per 1,000 generated tokens**. Direct answering delivered **0.989**. Any load-dependent choice among the same exits on these trajectories faces this bound.

If we only require at least 5,970 correct answers, exactly two points below full thinking, a selector with access to future grades and lengths could save up to 31.47% of thinking tokens. It would start with the earliest legal exit for every trace, then pay the smallest additional token costs needed to reach 5,970 correct. This calculation uses a point accuracy constraint. Both bounds apply to these archived prefixes and the adjacent-agreement rule. GPU time and on-time delivery remain live measurements.

## What the checkpoints measure

Qwen3-1.7B generated 16 reasoning traces per MATH-500 question. The collector asked the model to give an answer from each available prefix at 256, 512 and 1,024 tokens. Each probe used greedy decoding. The reference continued the same reasoning trajectory until it ended or reached 2,048 tokens. The archived answers were explicitly elicited. A live implementation would have to generate them, preserve the reasoning stream and account for work during each decision. [Label collector](../../../tcr_pipeline_full/tcr_pipeline/01_label_rollouts.py) · [Cap correction](../../../tcr_pipeline_full/tcr_pipeline/01d_merge_nothink_cap.py)

The risk models estimate how often an early answer is wrong and would become correct with more thinking. A trace can exit only when consecutive nonempty normalized answers match. For example, at 512 tokens the model can see the prompt length and the two answers elicited so far. Final correctness supplies a training label. The augmented model also sees a previously saved representation of the prompt, extracted before reasoning. The archive has no intermediate model states or token probabilities.

Each reported prediction comes from a model trained on other questions. All 16 traces of a question stay together through calibration, threshold selection and evaluation. A separate model scores each checkpoint. The 1,024-token diagnostic includes every eligible agreement at that point. Each policy returns the first accepted answer and pays for every probe up to that decision. All agreement controls use the same probe schedule, including the 256-token readout. [Study design](design.md) · [Training and evaluation](../../../tcr_pipeline_full/tcr_pipeline/thinking_stops.py)

The 95% intervals resample 500 paired questions 10,000 times with the fitted policies held fixed. They describe this archive, which has already informed several studies. Probe timings, pressure readings, batching effects and live deadlines are absent. Correct answers per 1,000 generated tokens count all readouts and exclude prefill. The direct comparison uses separate generations of the same questions.

## Reproduce on CPU

From the repository root, replay the published stopping decisions and reconstruct grades and token charges from the original thinking and direct-generation labels. This step uses the standard library and works without the hidden-state archive. The score table records both eligible checkpoint probabilities, even for a trace that could have stopped sooner. A blank probability indicates an ineligible checkpoint. A stop code of 2,048 means the natural end or the full cap.

~~~sh
python3.12 docs/results/2026-12-16-thinking-stops/verify.py
~~~

Use the [evaluation environment](../../evaluation.md) to refit the prefix model. Each invocation needs a fresh output directory.

~~~sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python tcr_pipeline_full/tcr_pipeline/thinking_stops.py --output evaluation-results/stops-prefix
~~~

For both models, set `PROMPT_ARCHIVE` to the December 2 archive identified by its SHA-256 in the [feature manifest](../2026-12-02-probe-evaluation/feature-manifest.json). The original [cluster archive location](../2026-12-02-dynamic-load-pilot-a6000/sources.json) is recorded as `feature_reference`. These prompt features came from a separate A6000 FP16 extraction. The response labels came from the original 4080 run.

~~~sh
python tcr_pipeline_full/tcr_pipeline/thinking_stops.py --hidden "$PROMPT_ARCHIVE" --output evaluation-results/stops-both
~~~

CPU job `14456106` fit both models. Jobs `14456129` and `14456170` reconstructed all 12 sets of outcomes from the saved probabilities, original thinking labels and separate direct samples. The full CPU suite reported 244 passes, including four tests for the stopping analysis. [Measurements, fold limits, calibration, input hashes and versions](results.json) · [Held-out probabilities and choices](held-out.csv.gz) · [Independent replay](verify.py) · [Stopping tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_thinking_stops.py)
