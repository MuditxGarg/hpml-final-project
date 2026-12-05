# Three direct-answer budgets on recorded arrivals

6/6 serving blocks completed on 162 distinct questions. The 24 matched cells produced 972 real target decisions. The A6000 allocation lasted 2.78 hours.

Standard cheap remains the recommended default under the prespecified decision criteria.

| Condition | Timely correct / offered | Eventual correct | Generated target tokens | Timely / attributed GPU-s | Whole-cell goodput / s | Background intervals missed |
|---|---:|---:|---:|---:|---:|---:|
| Standard cheap | 234/324 | 234 | 230,086 | 2.911 | 2.503 | 0 |
| Cap only | 212/324 | 212 | 192,952 | 3.130 | 2.498 | 0 |
| Cap plus final | 225/324 | 225 | 194,593 | 3.295 | 2.504 | 0 |

## Paired comparisons

| Comparison | Relative efficiency change (%) | Absolute efficiency difference | Timely accuracy difference (percentage points) |
|---|---:|---:|---:|
| Cap only minus Standard cheap | +7.5 [-1.0, +16.9] | +0.219 [-0.032, +0.463] | -6.8 [-11.1, -2.5] |
| Cap plus final minus Standard cheap | +13.2 [+4.2, +23.2] | +0.384 [+0.130, +0.627] | -2.8 [-6.8, +1.2] |
| Cap plus final minus Cap only | +5.3 [-0.9, +12.3] | +0.165 [-0.031, +0.362] | +4.0 [+0.3, +7.7] |

Intervals use 10,000 paired resamples within panels. The two candidate decisions require a lower efficiency bound above +5%, a lower timely-accuracy bound of at least −5 points, all candidate background intervals on time and clean power comparisons.

- Cap only fell short on efficiency, quality.
- Cap plus final fell short on efficiency, quality.

![Paired efficiency and timely accuracy](figures/budget-comparison.png)

## What the final request added

The cap-plus-final strategy requested 67 continuations, generated 1,648 continuation tokens and delivered 10 correct answers on time after a continuation. Across the two live capped arms, 203 offers were timely and correct in both, 9 only with the cap alone, 22 only with the continuation policy and 90 in neither. The initial generated texts matched exactly on 106/324 paired offers. Among 7 matching prefixes followed by a final request, 1 yielded a timely correct answer.

## Workload and system checks

Fresh calibration selected 2 and 4 background requests/s. The loose deadline was 26.572 seconds. Across all cells, 0/96 interval checks exceeded the deadline or lacked a finite p95. The power check produced 0 warnings. Whole-cell goodput counts both timely correct targets and timely background requests per wall-clock second. Its denominator includes warm-up and drain.

![Background arrival rates](figures/recorded-arrivals.png)

## Deadline sensitivity

As a secondary check, the tight deadline was 13.286 seconds. Each column counts correct target answers out of the same offers.

| Strategy | Tight deadline | Loose deadline | With no latency cutoff |
|---|---:|---:|---:|
| Standard cheap | 220/324 | 234/324 | 234/324 |
| Cap only | 212/324 | 212/324 | 212/324 |
| Cap plus final | 224/324 | 225/324 | 225/324 |

Invocation spacing comes from six time-scaled excerpts of the Azure conversation trace. Background prompts and generation lengths come from this project. Target GPU time is estimated by generated-token share. The intervals condition on one server, six excerpts and the historically explored MATH-500 corpus. [Azure trace documentation](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md) · [Patel et al., Splitwise, ISCA 2024](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/)

[Frozen design](design.md) · [Formal results](result.json) · [Execution](execution.json) · [Allocation](slurm-accounting.txt)

[Cells](cells.csv) · [Target stages](target-stages.csv) · [Background by interval](background-by-interval.csv) · [Recorded arrivals](arrivals.json) · [Source hashes](sources.json) · [Figure PDF](figures/budget-comparison.pdf)

The project decision compares all three candidate budgets against their matched standards. [Combined results and interpretation](PROJECT-DECISION.md) · [Final allocation and validation records](completion.json)
