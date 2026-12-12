# Fixed-budget performance by recent offered load

Each traffic block contributes equal numbers of quieter and busier target arrivals. Across all six blocks, the median number of background arrivals in the preceding ten seconds was 26 in the quieter half and 34 in the busier half.

| Arrival group | Strategy | Timely correct / offered | Timely correct / attributed GPU-s |
|---|---|---:|---:|
| Quieter | Standard cheap | 122/162 | 3.021 |
| Quieter | Cap only | 111/162 | 3.266 |
| Quieter | Cap plus final | 114/162 | 3.299 |
| Busier | Standard cheap | 112/162 | 2.800 |
| Busier | Cap only | 101/162 | 2.993 |
| Busier | Cap plus final | 111/162 | 3.291 |

## Change from standard, busier half minus quieter half

| Fixed strategy | Difference in timely accuracy effects (percentage points) | Difference in relative efficiency gains (percentage points) |
|---|---:|---:|
| Cap only | +0.0 [-7.5, +7.6] | -1.2 [-16.2, +14.2] |
| Cap plus final | +4.3 [-2.4, +11.4] | +8.3 [-7.5, +24.7] |

Positive values indicate a larger improvement over standard in the busier half. The 95% intervals resample questions within panels and keep repeats together. The groups describe recent scheduled arrivals. A controller that switches budgets would need a live test to measure its effect on subsequent requests.

[Secondary design](load-strata-design.md) · [Estimates and intervals](load-strata.json) · [Arrival assignments](load-strata-offers.csv) · [Main experiment](README.md)
