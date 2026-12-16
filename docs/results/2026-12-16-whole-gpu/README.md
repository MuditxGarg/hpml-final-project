# Can a KV policy beat one fixed action on a whole GPU?

**Sometimes on the observed counts, with little evidence that the advantage survives a change in load.** The strongest example on the A100 was a 6.13% throughput gain over always answering directly across separate light and busy episodes. A two-entry rule chosen on earlier runs came within 0.22% of the switch. In a continuous replay with a queue that carried over, the switch gained just 0.09% over direct answering. The original studies counted three fixed actions. These measurements cannot establish a win over the 25 in the queued stopping study.

This CPU reanalysis uses 396 measured serving cells from 17 archived series, comprising 71 matched seed and workload blocks and 52,000 offers across actions. The same questions appear many times. We did not issue new model requests. [Analysis plan](design.md) · [Input paths, hashes and episode mixtures](analysis.json) · [Cell counters](cells.csv) · [Totals](totals.csv) · [All comparisons](comparisons.csv)

## Continuous changes in load

![Point estimates and seed resampling intervals for every multi-seed continuous comparison. Two of nine rate changes are positive.](changing.svg)

For each workload, divide the sum of correct target answers delivered within that study’s loose deadline by the sum of measured cell wall times. The fraction includes the whole time spent serving simultaneous background traffic, warm-up and drain to telemetry resolution. Recompute that rate for each fixed choice and take the highest. In these experiments the choices were one direct answer, four direct samples and one deep answer. Each controller keeps its own measured queue, timings and answers.

On the [five-seed A100 replay](../2026-12-02-a100-switching-load/README.md) the loose deadline was 19.146 seconds and the tight deadline was 9.573 seconds. Each action received 750 target and 11,521 background requests.

| Action | Timely correct | Whole GPU-s | Timely correct per GPU-s | Correct by tight deadline | Background on time at loose deadline |
|---|---:|---:|---:|---:|---:|
| Direct | 533 | 2,390.73 | 0.222944 | 490 | 11,521 |
| Four direct samples | 491 | 2,479.38 | 0.198033 | 360 | 8,385 |
| Deep | 346 | 2,484.22 | 0.139279 | 76 | 8,195 |
| KV ladder | 537 | 2,411.40 | 0.222693 | 269 | 11,077 |
| KV switch | 535 | 2,397.50 | 0.223149 | 266 | 11,470 |

The ladder delivered four more timely correct answers than direct but needed 20.66 additional seconds, so its rate was 0.11% lower. The switch delivered two more and needed 6.77 additional seconds. Its advantage was 0.000205 per second, with a paired seed resampling interval of −0.00574 to +0.00716. Adding one second to each switch cell and subtracting one from each fixed cell reverses that sign. The switch gained 16 timely correct answers in the light phase and lost 14 in the busy phase. It missed 51 background deadlines that direct met in aggregate. See [the original phase analysis](../2026-12-02-a100-switching-load/README.md#where-the-two-answer-difference-came-from) for the delays in the pressure signal.

The other positive repeated comparison was the 4080 square wave at +1.28%. The same ladder lost 0.68% on the step and 1.31% with longer phases. The A6000 comparisons lost between 1.43% and 10.15%. The figure covers all nine comparisons with at least two seeds on continuously changing workloads. Three additional single-seed screens, including a +9.21% A6000 pilot, appear only in the tables.

## What if the load is known before the run?

In the [earlier A100 measurements](../2026-11-30-cross-gpu/README.md), four direct samples had the best rate in light traffic and one direct answer had the best rate in busy traffic. We carried that choice unchanged to the [later three-seed study](../2026-12-02-controller-v3-a100/README.md) with the same deadlines. Take one entire light run and one entire busy run per seed. Resetting between them removes any need to detect a transition. Direct, the earlier load rule and the switch met all 13,649 loose background deadlines. The ladder missed 69.

| Policy | Light hits / 450 | Busy hits / 450 | Total / 900 | GPU-s | Correct on time per GPU-s | Tight hits / 900 |
|---|---:|---:|---:|---:|---:|---:|
| Direct | 310 | 323 | 633 | 2,862.72 | 0.221118 | 603 |
| KV ladder | 338 | 312 | 650 | 2,877.67 | 0.225877 | 364 |
| Earlier load rule | 348 | 323 | 671 | 2,865.47 | 0.234168 | 596 |
| KV switch | 358 | 315 | 673 | 2,867.84 | 0.234672 | 371 |

The switch gained ten light hits and lost eight busy hits against the rule. It beat the rule on one of three paired seeds. The earlier rule captured about 96% of the rate improvement over direct, retained 225 more tight hits than the switch, and delivered 8,891 tight background responses versus 8,864. Leaving one later seed out at a time selected the same two actions. The switch beat every single fixed action on the measured mixture until the busy share reached about 85.7% of episodes. This is a break-even calculation with measured episode costs, not a prediction for a continuous queue.

The [4080 three-seed compilation](../2026-11-22-controller-150q-three-seeds-4080/README.md) illustrates another tradeoff. The ladder improved the two-episode rate by 4.41% while missing 150 of 13,727 loose background deadlines. Direct met all of them. That compilation uses fixed and policy cells from different sessions. The later A100 study also flagged a power deviation for one contended four-sample cell. Neither the transferred rule nor the direct comparator uses that cell.

## Interpretation and limitations

- Of 53 controller comparisons across individual workloads and paired episodes, 19 had positive whole-device point estimates. They overlap and include exploratory ablations. Zero beat the strongest fixed action when scored by the tight deadline or by the original target-attributed GPU seconds at the loose deadline. Attribution multiplies a cell's wall time by the fraction of generated tokens assigned to each traffic class, giving an economical direct answer credit for using a small fraction of the device. The whole-device question gives credit for productive use of spare capacity.
- We enumerated ordered seed resamples and selected the best fixed action again each time. Two to five seeds provide little information about independent repetitions. The intervals describe variation in those observations. The most favorable one-sided sign test against all three fixed actions gave p = 0.125, with all 42 multi-seed comparisons at 1 after Holm correction within the two prespecified families. This tests consistency of seed wins, a different estimand from the pooled rate. Single seeds get no interval or test.
- Different machines, cache configurations, power states, deadlines, target cohorts, and calibration sessions remain separate. The L4 study is partial. The archived A100 changing-load run has [a recovered scoring record](../2026-12-02-a100-switching-load/README.md#reproduce-on-cpu) for one interrupted uploader. No request timestamps were inferred for that run. Wall time is the [first-to-last recorded telemetry interval](../../../tcr_pipeline_full/tcr_pipeline/matched_real_answers.py), which differs from end-to-end allocation billing.
- A useful next comparison is a measured change in load against the strongest fixed rule **and** a simple load-only baseline. For the queued stopping policy, also compare with its constant-pressure versions. A win over fixed budgets alone would leave the value of the pressure signal unresolved.

## Reproduce on CPU

Run from the repository root with Python 3.9 and a fresh output directory. Only the standard library and checked-in data are needed.

~~~sh
dir=docs/results/2026-12-16-whole-gpu
out=evaluation-results/whole-gpu-replay
python3.9 tcr_pipeline_full/tcr_pipeline/whole_gpu.py --output "$out"
for file in cells.csv totals.csv comparisons.csv analysis.json
do
  cmp "$out/$file" "$dir/$file"
done
python3.9 "$dir/verify.py"
python3.9 "$dir/plot.py" "$out/changing.svg"
cmp "$out/changing.svg" "$dir/changing.svg"
~~~

CPU job `14456501` produced the tables. Job `14456507` reconstructed every input cell and pooled rate, replayed the earlier load rule, and checked all paired intervals using counts of unordered samples with multinomial weights. [Estimator](../../../tcr_pipeline_full/tcr_pipeline/whole_gpu.py) · [Independent checks](verify.py) · [Unit tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_whole_gpu.py)
