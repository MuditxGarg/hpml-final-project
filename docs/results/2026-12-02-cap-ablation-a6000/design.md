# Live comparison of three direct-answer budgets

Test whether shortening direct responses improves timely answers per GPU-second while preserving timely accuracy. Keep standard cheap as the reference. The motivation came from two earlier studies in which the short final request produced two timely correct answers in 15 continuations and zero in another 15. [Earlier measurements](../2026-12-02-early-final-a6000/FOLLOWUP.md)

## Conditions

| Strategy | Action |
|---|---|
| Standard cheap | Generate one direct response with up to 2,048 tokens. |
| Cap only | Generate the same direct response with up to 1,024 tokens. Score its last usable boxed answer. |
| Cap plus final | Use the same 1,024-token first stage. If it hits the cap without a usable boxed answer, append the original final-answer cue to its exact prefix and request up to 48 greedy tokens under the same observation deadline. |
| Background control | Keep the arrival stream and omit all target work. |

Use the pinned Qwen3-1.7B checkpoint, one RTX A6000, BF16, vLLM, the same KV-cache capacity, generation settings and symbolic grader as the previous studies. Calibrate on the fresh server at 1.5, 2, 2.5, 3, 3.5, 4, 4.5 and 5 background requests/s with the existing sustained stability rules. The tight and loose deadlines are twice and four times the measured idle p95. All completion failures, late answers and unparseable outputs count in the target denominator.

## Questions, arrivals and order

Select 162 of the 169 eligible MATH-500 questions with seed 20261212, proportionally by difficulty. Exclude all IDs in the archived scored serving comparisons and earlier real-answer plans across the RTX 4080 and A6000. Split the sample into three difficulty-balanced panels of 54. Evaluate two serving repeats per panel. The benchmark has historical offline labels and is fresh specifically with respect to the serving comparisons.

Use six disjoint chronological excerpts from the original Azure conversation trace. Center one 864-arrival excerpt in each sixth of the file by row count. Assign one target to a seeded slot in each consecutive group of 16 invocations and use all other timestamps for background jobs. Independently shuffle the panel questions into its 54 target slots. Rescale all offsets in an excerpt by the same constant so the average target rate is 5% of the calibrated contended background rate. Background consequently averages 75% of that rate. Preserve the within-excerpt gaps. Use a 60-second light-load warm-up, the project's empirical background generation lengths, and background prompts outside the full target cohort. The production timestamps supply timing only. [Microsoft Azure dataset and license](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md) · [Patel et al., Splitwise, ISCA 2024](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/)

Use all six permutations of the three target conditions. Each panel's second order reverses its first, including control placement. Each target strategy occupies each relative position twice and has the same distribution of absolute positions. Replay exactly the same arrivals, target sample seeds, prompts and background lengths in all four cells of a block. Record the first-stage and continuation token charges separately.

## Decisions and uncertainty

The two candidate comparisons against standard cheap each require a lower bound above a **5% relative efficiency gain**, a lower bound at least **−5 percentage points on timely accuracy**, all 24 candidate background intervals within the loose deadline, and a clean control-relative GPU power check. The 5% efficiency threshold and five-point quality margin are research assumptions. For each candidate, require both one-sided 97.5% lower percentile bounds, equivalent to the lower ends of two-sided 95% intervals. Each candidate's joint claim is an intersection of those tests and the two selection claims split the one-sided 5% level. Use 10,000 paired question-bootstrap draws with fixed seed 20261213, stratifying by panel and keeping each question's two serving repeats together. These intervals condition on the six traffic excerpts and the measured server.

Calculate efficiency as total timely correct targets divided by the sum of target GPU wall-time shares attributed by generated tokens. Also report absolute efficiency differences, eventual correct answers, token totals, whole-cell goodput including background, and failure-aware nearest-rank background p95 in each quarter of each block. Report cap plus final minus cap only as a secondary component comparison. If both candidates meet the same guards, retain both as qualifying and use this component comparison to inform a choice. A complete study has 24 cells and 972 scored target offers. Keep partial blocks separate and require all six complete blocks for a default-change decision.
