# Early final answers under changing load

2 of two serving seeds completed on 50 questions. The 10 matched cells produced 400 target decisions. The loose latency target was 26.923 seconds.

Fixed early final minus standard cheap measured **+0.014 (95% CI -0.366 to +0.388) correct on-time answers per attributed GPU-second**. The paired timely-correct fraction difference was -0.040 (95% CI -0.110 to +0.020). The candidate fell short of the joint efficiency, timely-quality and background criteria.

| Condition | Timely / jobs | Eventual correct | Generated tokens | Correct on time / attributed GPU-s | Whole-cell goodput / s | Early final assigned | Second stages | Correct on time after stage 2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1:0 | 81/100 | 81 | 60,455 | 3.749 | 2.449 | 0 | 0 | 0 |
| fixed-early-final | 77/100 | 77 | 57,064 | 3.763 | 2.438 | 100 | 15 | 2 |
| load-aware-early-final | 79/100 | 79 | 60,249 | 3.663 | 2.442 | 22 | 7 | 1 |
| mix-early-final | 79/100 | 79 | 58,759 | 3.757 | 2.445 | 47 | 4 | 0 |

## Does reacting to load help?

- Load-aware early final minus 1:0 measured -0.085 (95% CI -0.453 to +0.253) on efficiency and -0.020 (95% CI -0.090 to +0.040) on the timely-correct fraction.
- Load-aware early final minus fixed-early-final measured -0.100 (95% CI -0.402 to +0.193) on efficiency and +0.020 (95% CI -0.030 to +0.070) on the timely-correct fraction.
- Load-aware early final minus mix-early-final measured -0.093 (95% CI -0.474 to +0.221) on efficiency and +0.000 (95% CI -0.050 to +0.040) on the timely-correct fraction.

Across all conditions, 0 of 80 background arrival phases exceeded the loose target or had an unavailable p95. The power check recorded 0 warnings.

Intervals use 2,000 paired resamples of questions with serving repeats kept together. Secondary intervals are pointwise. Token attribution charges both generations and approximates GPU time by generated-token share. Whole-cell goodput also counts timely synthetic background requests. The stage-2 counts describe delivered answers and do not identify which individual responses the intervention rescued.

[Frozen design](design.md) · [Pilot results](result.json) · [All paired intervals](summary.json) · [Target stages](target-stages.csv) · [Background phases](background-by-phase.csv) · [Calibration](calibration.json) · [Allocation](slurm-accounting.txt) · [Source hashes](sources.json)

## Matched answers

Each row pairs the two fixed strategies on the same question and serving seed. The second-stage groups use the trigger observed in the early-final cell. They describe observed pairs in two live workloads.

| Pairs | Jobs | Both timely and correct | Standard only | Early final only | Neither | Standard tokens | Early-final tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| All pairs | 100 | 75 | 6 | 2 | 17 | 60,455 | 57,064 |
| Second stage requested | 15 | 2 | 2 | 0 | 11 | 17,648 | 15,713 |
| Single stage | 85 | 73 | 4 | 2 | 6 | 42,807 | 41,351 |

Standard cheap reached 1,024 tokens on 10/100 target requests. The remaining 4,950 tokens represented 8.2% of its output, compared with 26.6% in the development cohort that motivated this cutoff. [Development measurements](design.md)

Fixed early final ran first in every completed seed block. Each cell had a 60-second background warm-up on the shared server. Additional counterbalanced orders would help assess sensitivity to cache and run order.

![Paired efficiency and quality differences](figures/paired-outcomes.png)

[Figure PDF](figures/paired-outcomes.pdf) · [Paired counts](paired-outcomes.csv) · [Figure source](paired_outcomes.py)

## Choices as the load changed

| Background rate at arrival | Strategy | Early final assigned / targets | Second stages | Timely correct | Timely / attributed GPU-s |
|---|---|---:|---:|---:|---:|
| Light | Standard cheap | 0/52 | 0 | 36 | 2.947 |
| Light | Fixed early final | 52/52 | 10 | 36 | 3.187 |
| Light | Load-aware | 7/52 | 4 | 37 | 3.076 |
| Light | Load-blind | 20/52 | 3 | 36 | 3.096 |
| Contended | Standard cheap | 0/48 | 0 | 45 | 4.792 |
| Contended | Fixed early final | 48/48 | 5 | 41 | 4.473 |
| Contended | Load-aware | 15/48 | 3 | 42 | 4.404 |
| Contended | Load-blind | 27/48 | 1 | 43 | 4.574 |

The load-aware policy fell back because a fresh load reading was unavailable on 0 targets. It reads queue length and KV-cache occupancy at arrival. Work from earlier phases can still be running. These phase comparisons are descriptive. [Phase counts and costs](routing-by-phase.csv)

Replaying the load-aware choices in fixed cells yielded an efficiency difference of -0.031 [-0.142, +0.067] versus uniformly assigning the same early-final share within each seed. Matching the share separately within light and contended arrivals gave -0.006 [-0.110, +0.088]. Replay minus directly measured efficiency was +0.049 [-0.264, +0.425] for load-aware routing and -0.023 [-0.339, +0.265] for the load-blind mixture. These exploratory intervals hold the observed questions and serving environment as the reference. [Equal-share calculation](equal-share-replay.json)

## Stopping at the first boxed answer

On the original 50-question development cohort, stopping immediately after the first usable boxed answer would have removed 180 of 41,485 re-tokenized output tokens (0.43%). The symbolic grade changed on 0 questions. This retrospective CPU calculation estimates token savings. It provides little reason to spend GPU time implementing first-box stopping for this workload. [Per-question calculation](development-box-stop.json) · [Screen source](screen_box_stop.py)

[Recorded-prefix comparison and next experiment](FOLLOWUP.md) · [GPU and CPU job accounting](session-accounting.json)

## Independent cohort check

The prospective check ran on 50 separate questions with standard cheap first. Fixed early final minus cheap measured +0.471 (95% CI +0.020 to +0.894) on efficiency and -0.020 (95% CI -0.100 to +0.060) on the timely-correct fraction. [Independent study](../2026-12-02-early-final-confirmation-a6000/README.md)

[Prospective design](confirmation-design.md) · [Decision](confirmation-decision.json)
