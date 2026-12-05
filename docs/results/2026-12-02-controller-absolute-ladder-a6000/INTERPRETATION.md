# Three-seed controller replication under changing load

Fixed cheap inference delivered **3.216** correct on-time answers per attributed GPU-second, compared with **1.993** for the two-action controller. The primary paired difference, controller minus cheap, was **-1.223 [-1.896, -0.723]**. Estimates in brackets are 95% intervals.

The run completed **3/3 serving seeds**, 24 cells and 1,575 target decisions on the same 75 questions. The primary outcome counts requests that returned a symbolically correct answer within 26.288 seconds.

| Condition | Correct on time / jobs | Correct eventually | On time / attributed GPU-s | Whole-cell goodput / s | Measurement preemptions | Worst background phase p95 |
|---|---:|---:|---:|---:|---:|---:|
| Fixed cheap | 156/225 | 157 | 3.216 | 3.032 | 237 | 20.26 s |
| Fixed depth | 86/225 | 173 | 0.789 | 2.879 | 2228 | 27.94 s |
| Fixed width | 156/225 | 168 | 0.903 | 2.911 | 3267 | 29.46 s |
| Original controller | 141/225 | 160 | 1.281 | 2.982 | 1822 | 28.01 s |
| Two-action controller | 144/225 | 164 | 1.993 | 3.015 | 896 | 24.46 s |
| Original load-blind mixture | 114/225 | 163 | 0.919 | 2.905 | 2139 | 30.46 s |
| Two-action load-blind mixture | 120/225 | 163 | 1.307 | 2.930 | 1389 | 27.96 s |

Fixed depth produced 173 correct answers eventually. Of those, 87 arrived after the deadline. Cheap inference produced 157 correct answers and delivered 156 on time.

The timely-correct fraction difference between the two-action controller and cheap was -0.053 [-0.116, +0.009]. The controller used 72.26 attributed target seconds and cheap used 48.51. Attribution divides whole-cell wall time by generated-token share. Whole-cell goodput also credits on-time synthetic background requests.

## Width and the value of load feedback

Removing width changed efficiency by **+0.712 [+0.488, +0.945]** relative to the original controller. Original and two-action controllers recorded 1822 and 896 preemptions in the measurement windows. The two-action controller minus its load-blind mixture measured +0.686 [+0.415, +0.983]. The controller chose depth 92/225 times; the mixture chose it 164/225 times. This contrast includes the effect of the realized action shares.

The controller exceeded the background deadline in 0 of 24 seed/arrival phases. Across all conditions, 10 of 192 phase checks failed. The power check flagged 0 warnings. [Per-phase measurements](background-by-phase.csv) · [Measurement and full-trace counters](telemetry-windows.csv)

## Serving repeats

| Serving seed | Cheap timely | Controller timely | Cheap efficiency | Controller efficiency | Controller minus cheap |
|---|---:|---:|---:|---:|---:|
| 20261204 | 53/75 | 51/75 | 3.187 | 2.055 | -1.132 |
| 20261205 | 50/75 | 49/75 | 3.172 | 2.085 | -1.086 |
| 20261206 | 53/75 | 44/75 | 3.289 | 1.837 | -1.452 |

## Which load phase did the target enter?

| Arrival phase | Cheap timely / jobs | Controller timely / jobs | Controller minus cheap efficiency |
|---|---:|---:|---:|
| Light | 77/114 | 74/114 | -1.412 [-2.273, -0.801] |
| Contended | 79/111 | 70/111 | -0.889 [-1.511, -0.284] |

A target can finish in a later phase. Phase-specific cost uses each job’s share of whole-cell generated tokens. The phase contrasts are exploratory. [Target results by seed and arrival phase](targets-by-phase.csv)

The 2,000 paired bootstrap draws resample questions and keep their serving repeats together. Secondary intervals are pointwise. These data cover one A6000 and one synthetic traffic family. Earlier MATH-500 exploration also limits generalization.

## Selective computation

**Retrying a missing answer with depth.** A cheap response ended without a parsed answer on 18/225 arrivals. 9 could have started a retry by the loose deadline. Adding the two fixed-action latencies yielded 0 additional timely correct answers. Even an instantaneous second stage would have yielded 2 from these observed deep answers. Charging both stages changed estimated efficiency from 3.216 to 2.643. [Retry calculations](fallback-screen.json)

**Selecting depth from the prompt.** A character-based ridge model selected the same eight of 75 questions for depth before the first target was served. The other 67 stayed on cheap. Historical training used 375 questions after excluding the pilot and evaluation cohorts. The fixed-cell estimate was 2.848 on-time correct answers per attributed GPU-second, with paired gaps of -0.368 [-0.804, -0.060] versus cheap and +0.145 [-0.202, +0.507] versus the expected totals of a uniform depth allocation of identical size. These estimates reuse timings in the fixed-action cells. [Frozen assignments](prompt-assignments.json) · [Prompt screen](prompt-screen.json)

**Checking the replay approximation.** Each measured load-blind mixture provides a comparison between its live efficiency and the prediction from replaying its exact choices in fixed-action cells.
The replay-minus-live difference for original load-blind mixture was -0.014 [-0.103, +0.075].
The replay-minus-live difference for two-action load-blind mixture was -0.195 [-0.336, -0.064].
Server interference and queue state can change when the action mix changes. [Mixture validation](mixture-replay.json)

**Holding the amount of depth fixed.** Replaying the controller’s observed choices against an allocation with the same depth count in each seed gave an efficiency difference of +0.146 [+0.023, +0.280]. Matching depth counts within light and contended arrivals separately gave +0.074 [-0.031, +0.191]. The controller replay itself differed from the directly served controller by -0.109 [-0.322, +0.099]. This exploratory comparison was added after the first seed and uses expected uniform allocations in the fixed-action cells. [Equal-share replay](routing-shares.json) · [Timing and design](routing-share-design.json)


## Calibration, verification and follow-up

An absolute sustained ladder established 2.500 light and 4.500 contended background requests/s. The earlier one-seed calibration selected 2.128 and 3.952 requests/s. The studies exercised different operating points and their results were analyzed separately. The primary GPU allocation lasted 3.495 hours. The independent audit completed 4,904 checks. [Calibration diagnosis](CALIBRATION.md) · [Full tables and traces](README.md) · [Slurm accounting](slurm-accounting.txt)

The subsequent pilot limited long non-thinking responses and requested a short boxed final answer from the retained work. It evaluated four target strategies on 50 separate questions. A further 50-question check compared the two fixed strategies in reverse order. [Early-final pilot](../2026-12-02-early-final-a6000/README.md) · [Independent check](../2026-12-02-early-final-confirmation-a6000/README.md)
