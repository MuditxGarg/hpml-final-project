# What if one intermediate answer is enough?

**Removing the agreement requirement opens up a theoretical opportunity that the available signals could not identify.** With hindsight, returning only correct early answers could save 35.71% of thinking. A learned rule targeting 25% saved 23.22% on held-out questions and lost 6.52 accuracy points. Among the rules that kept the lower accuracy bound within two points of full thinking, the largest saving was 5.44% of thinking and 3.76% of total generation.

The separate efficiency test was harder. Even if we knew every correct early answer in advance and could skip all unused probes for free, returning only correct early answers reached **0.709 correct per 1,000 generated tokens**. Direct answering reached **0.994**. Matching or beating direct on token efficiency is distinct from beating a fixed action on timely correct answers per GPU-second.

These CPU experiments reuse 400 MATH-500 development questions with 16 Qwen3-1.7B paths each. The 100 questions reserved for the independent-draft experiment are excluded. Earlier studies already used the development set. [Bound design](design.md) · [Exact optima](bounds.json) · [Prediction design](prediction-design.md) · [Held-out results](predictions.json)

## How perfect would the stop have to be?

At 256, 512 or 1,024 tokens, return the current nonempty answer or continue along the same reasoning path. A natural finish ends the request. Always include the final answer, and charge each earlier requested readout even if it was empty or rejected. No draft, no vote, and no dropped requests. The table uses all three readouts. The selector has access to future grades and lengths and must preserve at least 4,797 correct answers, two accuracy points below full thinking.

| Policy or hindsight restriction | Correct / 6,400 | Wrong early returns | Lost vs full | Gained vs full | Thinking saved | All generation saved | Correct per 1,000 generated |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full thinking | 4,925 | 0 | 0 | 0 | 0% | 0% | 0.449 |
| Only correct early returns | 5,017 | 0 | 0 | 92 | 35.71% | 34.31% | 0.697 |
| Also allow wrong early returns when full would be wrong | 5,017 | 1,381 | 0 | 92 | 58.36% | 57.40% | 1.075 |
| Allow any nonempty early return within the accuracy floor | 4,797 | 1,601 | 220 | 92 | 61.98% | 61.13% | 1.126 |
| Direct, independent generations | 4,593 | — | — | — | — | 57.85% | 0.994 |

The direct reference uses a 2,048-token output cap. A 762-token cap chosen in hindsight maximized the direct rate at 1.124, with just 58.53% accuracy. The last hindsight policy barely exceeded that rate despite knowing exactly which answers would change. With at most two scheduled checkpoints, even the best unrestricted hindsight policy within the accuracy floor stayed below the ordinary direct rate. Its maximum was 0.970 for checks at 256 and 1,024.

**To strictly beat ordinary direct answering, even a perfect selector needs at least 1,169 wrong early returns** with all three readouts charged. That is 18.27% of offers. A witness attains the bound without losing any full-depth successes by shortening paths on which full thinking would also fail. Allowing the selector to skip every unused readout lowers the minimum to 1,126. These are necessary early errors on this archive. They do not imply 1,126 new errors caused by stopping.

For each path we retained the cheapest correct and incorrect option allowed by each restriction. Sorting the marginal cost of changing a miss to a hit gives the lowest cost for each feasible hit count. For the minimum number of early errors we first maximized successes minus the reference rate times cost without early errors. We then admitted wrong early returns in order of the largest improvement in that objective until the total was strictly positive. This relaxation gives a lower bound. The witnesses above also met the accuracy constraint, so the bound is attained. [Independent verification](verify.py) maximizes a linear payoff with the quality constraint and checks the crossover separately.

## Can we tell which answers would be fixed?

The primary model predicts a correction, no grade change, or a spoiled answer if reasoning continues. It ranks early exits by the net expected accuracy cost per thousand remaining thinking tokens. The alternative predicts the probability the current answer is wrong. Both see prompt length and the current and previous readouts. The augmented fits also see the layer-28 representation of the prompt. Each decision uses only evidence available by its own checkpoint. The [earlier agreement study](../2026-12-16-thinking-stops/README.md) required two matching answers before considering a stop. No such requirement applies here.

| Score and training goal | Correct | Lost / gained | Thinking saved | Total saved | Accuracy change vs full, points [95% interval] |
|---|---:|---:|---:|---:|---:|
| Net cost with prompt vector, 25% target | 4,508 | 426 / 9 | 23.22% | 21.78% | −6.52 [−8.31, −4.88] |
| Net cost with prompt vector, quality | 4,842 | 84 / 1 | 3.30% | 1.63% | −1.30 [−2.14, −0.61] |
| Error with prompt vector, 25% target | 4,320 | 621 / 16 | 23.04% | 21.51% | −9.45 [−11.64, −7.42] |
| Error with prompt vector, quality | 4,852 | 74 / 1 | 5.44% | 3.76% | −1.14 [−1.83, −0.58] |
| Net cost without vector, 25% target | 4,333 | 614 / 22 | 24.12% | 22.67% | −9.25 [−11.23, −7.38] |
| Net cost without vector, quality | 4,860 | 67 / 2 | 3.23% | 1.56% | −1.02 [−1.63, −0.52] |
| Error without vector, 25% target | 4,301 | 645 / 21 | 24.55% | 22.99% | −9.75 [−11.81, −7.83] |
| Error without vector, quality | 4,860 | 65 / 0 | 3.00% | 1.30% | −1.02 [−1.80, −0.42] |
| First nonempty answer | 1,490 | 3,468 / 33 | 84.77% | 84.25% | −53.67 [−57.63, −49.66] |
| Two adjacent nonempty answers agree | 3,803 | 1,152 / 30 | 43.29% | 41.97% | −17.53 [−20.06, −15.08] |

The primary rule stopped 632 paths at 256 tokens, 635 at 512 and 1,250 at 1,024. Of the 1,086 wrong early returns, 426 would have been corrected, while just nine early answers avoided a later error. The rule ended too many paths that still benefited from reasoning. This explains the gap between real predictions and the perfect selector.

Five outer question folds kept every lane of a question together. Three inner folds selected thresholds without scoring on the outer fold. No quota was enforced on evaluation questions. The intervals resample paired questions 10,000 times conditional on fitted decisions. They describe this archive. The tests exclude intermediate hidden states and token probabilities, which were never recorded. No queue, prefill, branch overhead or serving deadline can be reconstructed here. Further GPU testing of these specific rules is unwarranted.

## Reproduce on CPU

The independent replay needs only Python 3.12 and the repository. The fit uses the [evaluation environment](../../evaluation.md) and the [pinned prompt archive](../2026-12-02-probe-evaluation/feature-manifest.json). Use fresh output paths. The CSV stores out-of-fold scores even for later decisions that a policy might never reach. A blank score is ineligible.

~~~sh
dir=docs/results/2026-12-16-prefix-stopping
python3.12 "$dir/verify.py"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export OPENBLAS_CORETYPE=Haswell
python tcr_pipeline_full/tcr_pipeline/prefix_bounds.py --output evaluation-results/prefix-bounds.json
cmp evaluation-results/prefix-bounds.json "$dir/bounds.json"
python tcr_pipeline_full/tcr_pipeline/prefix_policy.py --hidden "$PROMPT_ARCHIVE" --output evaluation-results/prefix-fit
python "$dir/compare_fit.py" evaluation-results/prefix-fit
~~~

CPU jobs `14456542` and `14456597` computed the bounds and fit the models. Job `14456714` independently verified all optima and replayed the 12 policies from the original labels and [stored predictions](predictions.csv.gz). [Bounds code](../../../tcr_pipeline_full/tcr_pipeline/prefix_bounds.py) · [Policy code](../../../tcr_pipeline_full/tcr_pipeline/prefix_policy.py) · [Bounds tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_prefix_bounds.py) · [Policy tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_prefix_policy.py)

## Refit sensitivity

The raw score file is sensitive to the numerical implementation. A second fit on another x86 CPU with the same Python packages, seeds and one thread used the SkylakeX OpenBLAS kernel. It changed 22 of 51,200 learned decisions across eight policies. Five changes were in the primary rule, whose accuracy stayed at 4,508/6,400 and whose thinking savings went from 23.22% to 23.25%. The strongest rule inside the quality margin retained all of its decisions. [Default-kernel comparison](default-fit.json)

On that same machine, setting `OPENBLAS_CORETYPE=Haswell` as above reproduced **every stop decision and every reported result**. Of the nonempty scores, 943 differed by at most 2.23 × 10⁻¹⁶ in absolute value. The compressed files therefore have different hashes. Use the archived scores for exact replay. The OpenBLAS setting is specific to compatible x86 machines. [Pinned-kernel comparison](pinned-fit.json)

Job `14456890` stopped at the byte comparison of the default refit. Job `14457133` isolated the kernel effect on the first fold, and job `14457141` reran all five folds with the pinned kernel. Job `14457183` verified both sets against the original labels. The [refit check](compare_fit.py) validates the inputs and thresholds, reports changed scores, and fails if any returned action or outcome differs. Use `--describe-only` to record a sensitivity run.
