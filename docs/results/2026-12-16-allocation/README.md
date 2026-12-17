# What did the short answers add?

**Most of the previous efficiency gain came from which questions received work.** On 100 development questions the routed short answers added 0.69 accuracy points over spending the same expected tokens on a fraction of direct answers. The paired 95% interval ranged from −3.30 to +5.10 points. We also tested a rule that answers every request directly or with full reasoning. It saved 30.09% of output tokens, but the interval allowed a loss of 3.27 accuracy points. Neither result warrants a GPU run.

This CPU study reused Qwen3-1.7B samples from MATH-500. The 100 confirmation questions for the independent-draft study were excluded throughout. Both development panels had already informed [earlier work](../2026-12-16-budget-routing/README.md). [Design](design.md) · [Results and intervals](results.json) · [Held-out routing decisions](choices.csv)

## A control with the same token bill

Keep the direct assignments of the earlier efficiency-only router. On the other 40 questions, try an ordinary direct answer with probability 27.50% and return nothing otherwise. This spends the same expected total of 374.4 generated tokens per offer as the router. Count every unanswered offer as wrong. The fraction comes from aggregate costs alone. It is a diagnostic for the ratio's sensitivity to skipped work. It would leave requests unanswered in service.

| Allocation on the 100-question panel | Accuracy | Tokens per offer | Correct per 1,000 tokens |
|---|---:|---:|---:|
| Direct on every request | 73.88% | 676.3 | 1.092 |
| Spend the same budget on a random fraction of all requests | 40.89% | 374.4 | 1.092 |
| Keep direct assignments, use direct sometimes on the rest | 59.06% | 374.4 | 1.577 |
| Keep direct assignments, cap direct on the rest at 286–287 tokens | 53.94% | 374.4 | 1.441 |
| Earlier router with actual short answers | 59.75% | 374.4 | 1.596 |
| Return nothing for every short assignment | 53.44% | 259.9 | 2.056 |

The last row shows what goes wrong with maximizing a ratio alone. It improves efficiency further by losing 101 correct answers out of 1,600 offers. The cap control also distinguishes allocating enough work to finish some answers from truncating every answer at a similar length.

| Paired change at equal expected cost | Earlier 100 questions | Five-fold predictions on the other 300 |
|---|---:|---:|
| Select which questions get direct answers instead of rationing uniformly | +18.16 [13.48, 22.38] | +20.13 [17.40, 22.64] |
| Substitute short reasoning for the rationed direct answers | +0.69 [−3.30, 5.10] | +0.23 [−1.95, 2.51] |

Values are accuracy points with paired question intervals. The two rows add to the difference between the earlier router and uniform rationing. The short-answer estimate is uncertain in both panels. These comparisons cannot establish equivalence. All 10,000 resamples in each panel could match costs without clipping the control probability.

## Keep full reasoning available for harder requests

The conservative policy uses a direct answer if its predicted success is high and full reasoning otherwise. The cutoff targets 30% fewer generated tokens on inner training folds. Two comparisons rank requests by the predicted net cost in accuracy of avoiding depth per thousand tokens saved or by shorter prompts first. Predicting the benefit of extra computation follows the question posed by [Learning How Hard to Think](https://arxiv.org/abs/2410.04707). We fitted our own ridge models on archived features. No method sees another lane of a held-out question at decision time.

| Rule | Direct / 400 | Accuracy | Tokens saved vs full | Accuracy change vs full, points | Change vs best equal-cost mixture, points |
|---|---:|---:|---:|---:|---:|
| Direct success | 195 | 75.08% | 30.09% | −1.88 [−3.27, −0.53] | +0.82 [−0.41, 2.01] |
| Predicted benefit | 205 | 75.00% | 30.54% | −1.95 [−3.61, −0.34] | +0.79 [−0.42, 1.99] |
| Shorter prompts | 196 | 74.11% | 30.29% | −2.84 [−4.30, −1.41] | −0.13 [−1.37, 1.10] |

Full reasoning solved 4,925/6,400 with 1,712.2 generated tokens per offer. Direct answered 4,593 correctly with 721.8. The primary rule solved 4,805 with 1,197.0, or 0.627 correct per 1,000 tokens against 0.994 for direct. Its loss was 1.95 points on levels 1–3 and 1.81 points on levels 4–5. Its advantage over random assignment of the same fraction of direct answers within each test fold was +0.51 points [−0.69, +1.67].

The equal-cost comparison allows a random mixture of any two of the 25 original fixed choices and three additional direct caps. At the primary rule's cost, a mixture of 52.02% direct and 47.98% full reached 74.25%. Each resample optimizes the mixture again. Plurality scores average over subsets and lane order without replacement. Count empty keys as abstentions and break ties uniformly among leading keys. All sampled tokens count. The direct and full endpoints are the same for every controller.

## Do the decisions transfer to new generations?

We excluded all 119 shared eligible questions from fitting a separate router on the other 281. The frozen rule chose direct on 56. Each workload supplies three fixed-action trials per question. We looked up eventual grades, generated tokens and recorded deadline outcomes for the chosen actions. The four workloads share questions and cannot be counted as four independent benchmark samples.

| Workload | Correct / 357 | Change vs full, points | Tokens saved | Recorded timely correct for rule / direct / full |
|---|---:|---:|---:|---:|
| [4080 light](../2026-11-22-controller-150q-three-seeds-4080/README.md) | 270 | −0.84 [−4.76, 3.08] | 28.52% | 270 / 250 / 273 |
| 4080 busy | 264 | −1.12 [−4.76, 2.52] | 28.47% | 166 / 245 / 66 |
| [A6000 light first](../2026-11-30-varying-load-a6000/README.md) | 265 | −1.68 [−5.04, 1.68] | 29.68% | 232 / 244 / 219 |
| A6000 busy first | 275 | −0.28 [−3.64, 3.36] | 29.78% | 233 / 242 / 207 |

The rule beat neither endpoint consistently on the recorded timely outcomes. The queues belong to the original fixed actions. A live mixed policy would change the queues. No serving rate is inferred by combining these records. For measured whole-GPU comparisons see the [separate serving audit](../2026-12-16-whole-gpu/README.md).

## Reproduce on CPU

Use the [evaluation environment](../../evaluation.md) and the pinned layer-28 prompt archive described in the [feature manifest](../2026-12-02-probe-evaluation/feature-manifest.json). The independent replay uses the standard library and the checked-in pre-merge labels without requiring prompt features.

~~~sh
dir=docs/results/2026-12-16-allocation
python3.12 "$dir/verify.py"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
out=evaluation-results/allocation-replay
python tcr_pipeline_full/tcr_pipeline/allocation_controls.py --hidden "$PROMPT_ARCHIVE" --output "$out"
cmp "$out/choices.csv" "$dir/choices.csv"
cmp "$out/results.json" "$dir/results.json"
~~~

Use a new output directory. Numerical fits can depend on the recorded software versions and BLAS. Intervals are pointwise and conditional on the fitted decisions. They resample paired questions with their lanes intact. CPU job `14456462` fit and scored the alternatives. Job `14456677` independently reconstructed both control panels, the routing point estimates, the equal-cost interpolation and the four replay comparisons. [Code](../../../tcr_pipeline_full/tcr_pipeline/allocation_controls.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_allocation_controls.py) · [Checks](verify.py)
