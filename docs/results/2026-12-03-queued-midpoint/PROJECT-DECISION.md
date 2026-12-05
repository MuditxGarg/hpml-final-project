# Serving budgets and cache capacity under sustained queueing

Keep 2,048 tokens as the general serving reference. Advance fixed 1,536-token generation as the budget to test under overload. It improved timely throughput and saved energy, while the background deadline remained unmet. The tested queue-feedback rule supplied no measurable advantage over random shortening at the same frequency. [Frozen decision rules](design.md) · [Primary allocation](README.md)

## All 480 questions

The first L40S allocation completed nine panels. A second L40S with the same model, precision, cache size and driver reproduced both background-only qualification runs and served the final panel. Each question received all four target strategies on one GPU, with the same prompt, seed and arrival slot. The two-session estimates are supplementary to the original single-allocation decision. Together the jobs measured 1,920 target offers in 50 matched cells. [Across-session estimates](followup/across-session.json) · [Target records](followup/across-session-targets.csv)

| Comparison | Correct by 24.75 s | Relative target efficiency | Timely accuracy difference | Whole-server goodput difference |
|---|---:|---:|---:|---:|
| Fixed 1,536 versus standard 2,048 | 266/480 versus 257/480 | +13.8% [+6.8, +21.0] | +1.9 points [−0.8, +4.6] | +7.1% [+4.5, +10.3] |
| Queue-aware versus equal-share random | 262/480 versus 269/480 | −3.9% [−9.5, +2.0] | −1.5 points [−4.0, +1.0] | −0.4% [−2.7, +1.8] |

Brackets give paired 95% intervals. Target efficiency is timely correct answers per GPU-second attributed by output-token share. Whole-server goodput counts timely background deliveries plus timely correct answers per measured wall-second. The fixed cap used 8.4% fewer target tokens and reduced measured GPU joules per timely delivery by 6.6% (95% interval 4.3% to 9.0% lower). It produced 326 eventually correct answers against 324 for standard. [Matched cell measurements](followup/across-session-cells.csv) · [Paired-block and energy sensitivity](followup/across-session-sensitivity.json)

Both routers shortened exactly 160 of 480 targets. The feedback rule shortened all 160 while requests were waiting, versus 121 for random assignment. The quota overrode the feedback preference on 200 decisions. Every one of the 200 background p95 checks missed the 24.75-second deadline, including all 40 checks with background traffic alone. All ten control and standard cells met the sustained-queue criterion. [Audited estimates](followup/across-session.json) · [Qualification evidence](PILOTS.md)

## Original single-allocation decision

Across the first 432 questions the fixed cap improved target efficiency by 12.2% (95% CI +5.1% to +19.5%) and whole-server goodput by 7.9% (+5.3% to +11.1%). It met the registered efficiency, quality, power and queue checks. The background requirement failed in 36/36 quarters and the allocation time limit excluded the tenth panel. Compared with 2,048, mean background p95 still fell 1.01 seconds in pressure quarters and 1.31 seconds in recovery quarters. [Primary results](result.json) · [Background comparisons](BACKGROUND.md) · [Single-allocation energy](SENSITIVITY.md)

The earlier A6000 study found a +0.3% whole-server goodput change under lighter traces. The hardware, question sets and workloads differ between the experiments. A separate historical CPU screen gave prompt-based selection a +2.4% target-efficiency estimate against equal-share random assignment (95% CI −0.6% to +5.5%). [Previous budget comparison](../2026-12-02-cap-ablation-a6000/PROJECT-DECISION.md) · [Prompt ranking screen](PROMPT-SCREEN.md)

## Cache capacity

Doubling the KV cache from 55,664 to 111,328 tokens raised on-time background deliveries from 1,218/2,148 (56.7%) to 2,007/2,148 (93.4%). Mean pressure-quarter p95 fell 9.95 seconds, and measured preemptions fell from 4,528 to zero. The extra cache used about 6.1 GiB more GPU memory. The original cache missed the background p95 deadline in eight of eight quarters and the larger cache in four of eight. These are two paired traces on one L40S. [Background cache comparison](followup/README.md) · [Paired quarter records](followup/cache-quarters.csv)

On one mixed-traffic trace with the fixed 1,536-token cap, doubling the cache raised timely correct targets from 25/48 to 30/48 and timely background deliveries from 532/1,074 to 891/1,074. Whole-server goodput rose from 2.15 to 3.64 timely deliveries per second (+69.3%). Preemptions fell from 2,000 to zero. Eventual correct answers went from 32/48 to 30/48, and the larger cache still missed the background p95 deadline in three of four quarters. Both cells used the same GPU and replayed the first panel. The larger cache ran first, so this single ordered comparison establishes the magnitude only for that replay. [Mixed-traffic results and quarter latencies](mixed-cache/README.md)

## Next experiment

Prioritize cache capacity before further tuning the queue rule. Test both cache sizes with the 1,536- and 2,048-token budgets on new mixed-traffic traces. Alternate condition order and include a lower offered load to locate where the server can meet the 24.75-second background deadline. Compare timely and eventual correctness, background p95, whole-server goodput and GPU memory before choosing a default. [Original decision rules](design.md) · [Cache checks with real answers](mixed-cache/README.md)

The follow-up implements this comparison at three loads on 192 additional questions. [Cache and budget comparison](../2026-12-03-cache-budget-load/README.md)

The three GPU jobs used 5 h 8 min 16 s in total. The main comparison had 480 unique questions and 1,920 target offers. The final cache check added 96 repeat offers. All 133 CPU tests passed. [Verified accounting](completion.json) · [Estimates in JSON](project-decision.json) · [Test results](validation.json)
