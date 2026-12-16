# How sensitive is the best action to the target deadline?

**The best fixed action won on average in all 12 comparisons.** We rescored every deadline between the original tight and loose targets, holding service and timing fixed. On the A6000 with changing load the measured adaptive rate never exceeded the best fixed rate anywhere in the range. The 4080 did have narrow winning ranges. In light traffic, the most striking one came from a controller that selected the same deep action for every request.

This CPU study reuses the [whole-device comparison](../2026-12-16-whole-gpu/README.md) and four multi-seed archives containing individual answer times. No scoring cutoff was retuned. [Design](design.md) · [Integrated rates and intervals](curves.csv) · [All winning ranges and seed results](ranges.json) · [Monotonicity bounds](bounds.csv)

## Would a slightly different deadline change the conclusion?

The 4080 targets span 20.918–41.835 seconds. In the [three-seed 150-question study](../2026-11-22-controller-150q-three-seeds-4080/README.md), the ladder's throughput exceeded every fixed action at the following deadlines. Times are rounded. Each interval begins when a correct answer first counts. The upper endpoint is excluded unless it is the loose deadline and the advantage persists there.

| Workload | Pooled winning range, s | Share of range | Winning simultaneously in every seed, s |
|---|---:|---:|---:|
| Light | 34.682–38.695 | 19.19% | 35.002–37.396 |
| Busy | 41.259–41.835 | 2.75% | None |
| One light and one busy episode, each reset | 34.366–41.835 | 35.71% | 41.259–41.835 |

The two-episode gain at the loose deadline was 4.41%. The all-seed winning range extended only 0.576 seconds below that deadline. This is a comparison across reset episodes, so there is no continuously evolving queue between the two loads.

**What happened at 36 seconds in light traffic?** We inspected this illustrative point after seeing the curve. The ladder delivered 339 timely correct answers compared with 332 for four direct samples, 324 for deep and 315 for direct. It used the deep action on **450 of 450** offers. In the two separate deep runs, 41 offers succeeded on time only in the ladder run and 26 only in the fixed run. Once the deadline was relaxed, the fixed deep run had 345 eventual successes versus 340 for the ladder. Output token counts differed on 283 matched offers. The runs used distinct sessions. This crossover demonstrates that timing and generation differences alone can produce a narrow win without any adaptive choice.

## A deadline drawn uniformly across the range

For each correct answer, credit the fraction of the original deadline range at or above its recorded latency. Sum this credit and divide by the measured whole GPU-seconds, including background service. Select the single fixed action with the highest average rate. The last column is the absolute difference per 1,000 GPU-seconds and the middle 95% of all ordered resamples of the three seeds. All rows use the KV ladder unless stated otherwise.

| Study and load | Best fixed on average | Relative change | Difference per 1,000 GPU-s [seed interval] |
|---|---|---:|---:|
| 4080, 50 questions, light | Direct | −18.78% | −16.15 [−21.18, −14.67] |
| 4080, 50 questions, intermediate low | Four direct | −32.61% | −28.25 [−30.76, −25.83] |
| 4080, 50 questions, intermediate high | Direct | −18.04% | −15.24 [−19.73, −10.23] |
| 4080, 50 questions, busy | Direct | −7.89% | −6.64 [−9.84, −2.56] |
| 4080, 50 questions, paired episodes | Direct | −13.36% | −11.37 [−15.48, −6.89] |
| 4080, 150 questions, light | Four direct | −25.67% | −21.04 [−23.33, −18.30] |
| 4080, 150 questions, busy | Direct | −4.58% | −3.51 [−5.73, −1.84] |
| 4080, 150 questions, paired episodes | Direct | −14.60% | −11.45 [−14.30, −8.37] |
| A6000, light first | Four direct | −16.86% | −13.44 [−17.02, −9.87] |
| A6000, busy first | Four direct | −18.93% | −15.35 [−18.82, −12.81] |
| A6000, absolute ladder | Direct | −22.41% | −27.55 [−29.46, −25.43] |
| A6000, two actions | Direct | −20.13% | −24.74 [−28.28, −21.88] |

The 50-question 4080 study and both A6000 studies had no interval of pooled superiority. The A6000 ranges were 13.664–27.327 seconds in the [light-first and busy-first replays](../2026-11-30-varying-load-a6000/README.md) and 13.144–26.288 in the [absolute-ladder replay](../2026-12-02-controller-absolute-ladder-a6000/README.md). The uniform weights are a sensitivity analysis. They are not an empirical distribution of customer deadlines. These comparisons use three historical fixed actions and only three serving seeds. They do not establish performance on a new load, deadline or hardware configuration.

## Did the controller change actions?

The 36-second finding prompted a [separate descriptive check](action-design.md) of the 53 whole-device comparisons. Of 49 with complete action coverage, six used one action on every offer and 43 showed variation within at least one workload label. Pooled action counts do not reveal whether choices varied within a given seed. No single-action row beat the best of the three fixed alternatives at the loose deadline. Differences versus the identical fixed action ranged from eight fewer timely correct answers to twelve more. [Action totals and matched comparisons](actions.csv)

On the [A100 constant-rate study](../2026-12-02-controller-v3-a100/README.md), the switch chose deep on 448 of 450 light offers and direct on all 450 busy offers. The fixed deep and direct runs for those loads together yielded 662 timely successes, compared with 673 for the switch. In light traffic alone the switch gained 19 over deep with just two different assignments. In busy traffic it lost eight despite identical assignments. A hypothetical change affecting only the two reassigned requests could explain at most two extra correct answers. The remaining difference could involve queue spillovers, sampling or run-to-run variation. The stronger load rule learned from earlier cells chose four direct samples in light traffic and direct in busy traffic, delivering 671.

The two A100 changing-load comparisons lack action counts in the recovered tables. The partial L4 episode pair has unmatched aggregate seed coverage, and one 4080 cache stress test has two unclassified choices. All four rows stay marked in the data. The A100 and continuous 4080 archives lack individual completion times here. Their two endpoints alone cannot locate a crossover. For each historical comparison, including those with raw latencies, even the most favorable upper bound obtained by subtracting the best tight fixed rate from the loose adaptive rate was positive. Thus endpoint monotonicity by itself ruled out no possible interior win.

## Reproduce on CPU

From the repository root, use Python 3.9 and the standard library. The output directory must be new. The verifier integrates the curve with an independent event counter and validates each winning span. The action check uses the logged decisions, including the matched 4080 question and seed pairs.

~~~sh
dir=docs/results/2026-12-16-deadline-sensitivity
out=evaluation-results/deadline-replay
python3.9 tcr_pipeline_full/tcr_pipeline/deadline_sensitivity.py --output "$out"
python3.9 "$dir/verify.py"
python3.9 "$dir/actions.py" "$out/actions.csv"
for file in curves.csv bounds.csv ranges.json actions.csv
do
  cmp "$out/$file" "$dir/$file"
done
~~~

CPU jobs `14456879` and `14456940` computed and checked the curves. Job `14456953` audited the action assignments. [Estimator](../../../tcr_pipeline_full/tcr_pipeline/deadline_sensitivity.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_deadline_sensitivity.py) · [Curve verification](verify.py) · [Action check](actions.py)
