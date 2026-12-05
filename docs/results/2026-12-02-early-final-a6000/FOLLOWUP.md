# What to test next

The proposed three-way serving comparison is complete. It tested 162 further questions and included a separate live test of a 1,536-token budget. [Completed experiments and decision](../2026-12-02-cap-ablation-a6000/PROJECT-DECISION.md)

Keep standard cheap inference as the serving default. The early-final pilot saved 5.6% of target tokens and changed efficiency by +0.014 correct on-time answers per attributed GPU-second. The independent check saved 24.1% and improved efficiency by +0.471 (95% CI +0.020 to +0.894). Both studies allowed a timely-accuracy loss larger than the five-percentage-point research limit in their confidence intervals. [Two-seed pilot](README.md) · [Independent check](../2026-12-02-early-final-confirmation-a6000/README.md)

Workload composition is worth testing. In the standard cells, tokens beyond 1,024 accounted for 8.2% of output in the pilot and 26.2% in the independent check. Whole-cell goodput changed by −0.4% and +1.1%, respectively. Both studies used matched arrivals within each block. The question cohort, server and cell order also changed between studies, so these observations cannot establish which difference caused the larger gain. [Pilot stage counts](paired-outcomes.csv) · [Independent paired answers](../2026-12-02-early-final-confirmation-a6000/paired-answers.json)

## What the final request contributed

Every triggered first-stage response hit 1,024 tokens without a usable boxed answer. Removing the short final request from those recorded responses gives the following counts. A live cap-only policy could also change queue state, generation and latency.

| Experiment | Final requests | Tokens in those finals | Timely correct from those finals | Fixed early final, timely | Cap only on recorded prefixes, timely |
|---|---:|---:|---:|---:|---:|
| Pilot, two serving seeds | 15 | 353 | 2 | 77/100 | 75/100 |
| Independent check, one serving seed | 15 | 415 | 0 | 26/50 | 26/50 |

In the independent check, standard cheap produced a parseable answer on 41/50 requests and delivered 27 correct on time. Fixed early final produced a parseable answer on all 50 and delivered 26 correct on time. Correctness and whole-cell throughput should remain explicit endpoints. [Prefix and charge audit](follow-up-evidence.json) · [Analysis source](assess_followup.py)

## Next serving experiment

1. Compare three fixed strategies on fresh, representative questions and an independently recorded arrival trace. Use the standard 2,048-token limit, a 1,024-token cap alone, and the same cap followed by the short final request. Counterbalance the serving order on the same questions and record the share of standard output generated beyond the cap.
2. Freeze the quality margin and a practically worthwhile efficiency gain before serving. The two-repeat pilot variance suggests about **156 distinct questions** for an 80% chance that the lower 95% quality bound clears −5 points if the true effect is zero. The estimate rises to **431** if the true loss is two points. The one-repeat check gives 320 and 887, respectively. These approximations use 50 questions per variance estimate and address the quality endpoint alone. [Assumptions and calculations](follow-up-evidence.json)
3. Revisit the load-aware controller when a fixed strategy has demonstrated a useful tradeoff. Compare it with that fixed strategy and a live load-blind mixture calibrated to a similar action share. The pilot selected early final on 22/100 load-aware arrivals and 47/100 load-blind arrivals. A replay matching candidate shares within arrival phases estimated a −0.006 efficiency difference (95% interval −0.110 to +0.088). [Phase counts](routing-by-phase.csv) · [Equal-share replay](equal-share-replay.json)
