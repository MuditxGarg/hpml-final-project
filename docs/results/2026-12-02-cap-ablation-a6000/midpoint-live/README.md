# Live midpoint comparison

6/6 complete blocks produced 648 target offers on 162 questions in 18 cells. The A6000 allocation lasted 2.29 hours.

| Direct-answer budget | Correct by tight deadline | Correct by loose deadline | Eventual correct | Generated tokens | Timely / attributed GPU-s | Whole-cell goodput / s |
|---|---:|---:|---:|---:|---:|---:|
| Standard cheap | 227/324 | 240/324 | 240 | 235,469 | 2.917 | 2.503 |
| Midpoint cap | 232/324 | 242/324 | 242 | 221,509 | 3.127 | 2.512 |

The midpoint changed timely target efficiency by +7.2 [+1.4, +13.4]% and timely accuracy by +0.6 [-2.2, +3.4] percentage points. Brackets give paired 95% intervals. It used 5.9% fewer generated tokens. Total-system goodput changed by +0.3%.

Fresh calibration selected 2 and 4 requests/s. The tight and loose deadlines were 13.700 and 27.401 seconds. 0/72 background intervals missed the loose deadline. The midpoint missed 0. The control-relative power check produced 0 warnings.

Target GPU seconds are apportioned by generated-token share. Whole-cell goodput includes background delivery, warm-up and drain. The same 162 questions and six traffic excerpts appear in the three-way study. Both actions here ran against this allocation’s own standard baseline. The score intervals condition on these excerpts and this A6000.

[Audited target stages](target-stages.csv) · [Cells](cells.csv) · [Background intervals](background-by-interval.csv) · [Source hashes](sources.json)

[Frozen design](design.md) · [Formal results](result.json) · [Allocation](slurm-accounting.txt) · [Offline screen](../MIDPOINT.md)

The project decision compares all three candidate budgets against their matched standards. [Combined results and interpretation](../PROJECT-DECISION.md) · [Final allocation and validation records](../completion.json)
