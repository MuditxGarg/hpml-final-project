# Background impact of admitting target requests

Each row compares the same background requests in the same traffic blocks. Positive p95 differences indicate extra delay. A positive timely-delivery difference means more background requests met the loose deadline. Brackets give 95% intervals from paired block resampling.

| First versus second | Phase | Change in quarter p95 (s) | Change in timely deliveries (points) | Both pass | Only first passes | Only second passes | Both miss |
|---|---|---:|---:|---:|---:|---:|---:|
| Standard 2,048 versus Background only | Pressure | +3.28 [+2.68, +3.93] | -9.04 [-10.32, -7.95] | 0 | 0 | 0 | 18 |
| Standard 2,048 versus Background only | Recovery | +4.57 [+3.70, +5.43] | -17.27 [-20.93, -13.36] | 0 | 0 | 0 | 18 |
| Fixed 1,536 versus Background only | Pressure | +2.27 [+1.87, +2.68] | -6.42 [-7.35, -5.37] | 0 | 0 | 0 | 18 |
| Fixed 1,536 versus Background only | Recovery | +3.27 [+2.54, +3.97] | -12.16 [-14.90, -9.42] | 0 | 0 | 0 | 18 |
| Queue-aware versus Background only | Pressure | +2.66 [+2.24, +3.06] | -7.21 [-8.34, -6.13] | 0 | 0 | 0 | 18 |
| Queue-aware versus Background only | Recovery | +3.69 [+2.97, +4.37] | -14.33 [-18.08, -10.75] | 0 | 0 | 0 | 18 |
| Load-blind versus Background only | Pressure | +2.49 [+2.09, +2.85] | -7.39 [-8.91, -5.86] | 0 | 0 | 0 | 18 |
| Load-blind versus Background only | Recovery | +4.05 [+3.31, +4.80] | -13.33 [-17.51, -9.58] | 0 | 0 | 0 | 18 |
| Fixed 1,536 versus Standard 2,048 | Pressure | -1.01 [-1.51, -0.57] | +2.62 [+1.50, +3.79] | 0 | 0 | 0 | 18 |
| Fixed 1,536 versus Standard 2,048 | Recovery | -1.31 [-2.00, -0.48] | +5.11 [+2.86, +7.29] | 0 | 0 | 0 | 18 |
| Queue-aware versus Load-blind | Pressure | +0.17 [-0.21, +0.58] | +0.18 [-0.58, +0.96] | 0 | 0 | 0 | 18 |
| Queue-aware versus Load-blind | Recovery | -0.36 [-0.79, +0.05] | -1.01 [-2.70, +0.64] | 0 | 0 | 0 | 18 |

[Analysis design](background-impact-design.md) · [Paired results](background-impact.json) · [Measured quarters](background-by-quarter.csv)
