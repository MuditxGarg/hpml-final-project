# Serving budgets and queue-aware routing under sustained congestion

The final panel completed on a second L40S. The project decision includes all 480 questions and identifies both allocations. Separate cache experiments replayed the same arrivals at two cache sizes, first with background traffic and then with real target answers. [Project decision](PROJECT-DECISION.md) · [Background cache experiment](followup/README.md) · [Mixed-traffic cache experiment](mixed-cache/README.md) · [Pilot measurements](PILOTS.md) · [Historical prompt screen](PROMPT-SCREEN.md)

9 complete blocks produced 1,728 target offers on 432 distinct questions in 45 matched cells. The GPU allocation lasted 4.13 hours.

The fixed 1,536-token cap missed the requirements for changing the default. Its background p95 exceeded the deadline in 36/36 quarters. The control and standard met the sustained queue criterion in 9/9 and 9/9 blocks.

| Strategy | Correct by loose deadline | Correct by tight deadline | Eventual correct | Target tokens | Timely / attributed GPU-s | Whole-server goodput / s | Background p95 misses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard 2,048 | 232/432 | 101/432 | 289/432 | 327,700 | 3.406 | 1.990 | 36/36 |
| Fixed 1,536 | 236/432 | 111/432 | 289/432 | 299,443 | 3.820 | 2.148 | 36/36 |
| Queue-aware | 236/432 | 104/432 | 289/432 | 313,854 | 3.624 | 2.087 | 36/36 |
| Load-blind | 245/432 | 117/432 | 295/432 | 307,132 | 3.851 | 2.100 | 36/36 |
| Background only | — | — | — | 0 | — | 2.410 | 36/36 |

| Comparison | Relative target efficiency change (%) | Timely accuracy change (points) | Whole-server goodput change (%) |
|---|---:|---:|---:|
| Fixed 1,536 minus Standard 2,048 | +12.2 [+5.1, +19.5] | +0.9 [-1.9, +3.7] | +7.9 [+5.3, +11.1] |
| Queue-aware minus Load-blind | -5.9 [-11.5, +0.1] | -2.1 [-4.6, +0.5] | -0.6 [-3.2, +1.7] |
| Queue-aware minus Standard 2,048 | +6.4 [+0.1, +13.1] | +0.9 [-1.6, +3.5] | +4.8 [+2.1, +7.4] |
| Queue-aware minus Fixed 1,536 | -5.1 [-10.3, +0.4] | +0.0 [-2.1, +2.1] | -2.9 [-4.8, -1.1] |
| Load-blind minus Standard 2,048 | +13.1 [+7.0, +19.8] | +3.0 [+0.9, +5.3] | +5.5 [+3.0, +8.7] |

The primary decision requires a lower efficiency bound above +5%, a lower timely-accuracy bound of at least −5 points, every candidate background interval on time, clean power comparisons and verified congestion across all planned blocks. Target effects use 10,000 paired question resamples within panels. Whole-server intervals resample matched traffic blocks.

Fresh calibration selected 3 and 5.5 requests/s. The pressure quarters offered 399 background requests in 50 seconds (7.98/s). Recovery quarters offered 138 (2.76/s). The tight and loose deadlines were 12.37 and 24.75 seconds. Across conditions, 180/180 failure-aware background p95 checks missed the loose deadline. The power audit produced 0 warnings.

The queue-aware and blind strategies capped 144/432 and 144/432 targets. Queue feedback assigned the shorter budget with a positive waiting gauge 144 times, versus 110 for random assignment. The quota overrode feedback on 180 decisions. 0 queue-aware choices had stale or missing telemetry.

![Queue depth during the pressure and recovery cycles](queue-traces.png)

The independent questions come from the original MATH test set in the PRM800K development split. All MATH-500 IDs and normalized duplicates were excluded. Traffic and background token lengths are controlled experimental inputs. Target GPU time is allocated by output-token share. Whole-server goodput counts timely correct targets plus timely background deliveries per measured cell wall-second, including warm-up and drain. [PRM800K](https://github.com/openai/prm800k) · [MATH benchmark](https://github.com/hendrycks/math)

[Targets](targets.csv) · [Cells](cells.csv) · [Quota decisions](decisions.csv) · [Background p95](background-by-quarter.csv) · [Queue measurements](queue-by-quarter.csv) · [Frozen selected workload](selected-arrivals.json)

[Frozen design](design.md) · [Numerical results](result.json) · [Slurm accounting](slurm-accounting.txt)

[Whole-GPU energy and block sensitivity](SENSITIVITY.md) · [Background delay against matched controls](BACKGROUND.md) · [CPU validation](validation.json)
