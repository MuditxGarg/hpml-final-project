# How much work can the controller actually remove?

## Main result

The existing experiments support a narrower conclusion than a general advantage for load-aware routing: **shorter output budgets can improve serving throughput, but the tested queue-aware selector controls only a small fraction of total generated output and has not outperformed matched-quota random shortening.** An analysis of fixed-run output lengths distinguishes two limitations: limited removable work at a 1,536-token cap, and incomplete selection of that work. It does not establish an upper bound on GPU savings or throughput gains.

This section combines new offline calculations with existing live measurements. All input tables are pinned to repository commit `6f85f8a` (full commit and SHA-256 digests in `sources.json`). We analyze each workload separately; the same questions reused across cache/load settings are not pooled as independent samples. No new model inference was performed.

## 1. Observed budget changes: savings and quality depend on the serving regime

The direct comparison uses paired **real generations**, not truncated versions of a previously generated answer. In the sustained-queue experiment, changing the fixed cap from 2,048 to 1,536 tokens reduced target output by **8.36%** and increased whole-server timely throughput by **7.14%**. Correct-on-time answers increased from **257/480 to 266/480**. Eventual correctness changed from **324/480 to 326/480**, comprising **26 gains and 24 losses** across paired questions. The net eventual-accuracy change was +0.42 percentage points (conditional 95% interval −2.50 to +3.33); timely accuracy changed by +1.88 points (−0.83 to +4.58).

The independent cache/load sweep gives a different scale of throughput response. Across six configurations of 192 paired questions, the same budget reduction saved **4.22–9.03% of target output tokens**, but whole-server goodput changed by **−0.08% to +3.87%**. At low and medium load, changes were only −0.08% to +0.40%. All six conditional intervals for eventual-accuracy differences included zero. These intervals do not prove zero quality cost or equivalence. Nor do the gains/losses identify cap truncation as their sole cause: batching and numerical differences can change generated sequences even with matched prompts and seeds.

**Figure 1 — Observed budget and quality changes.** Left: target-token savings and whole-server goodput differences from actual paired runs. Right: eventual-accuracy differences, conditional question-bootstrap intervals, and observed gains/losses. Cache ×1 and ×2 mean 55,664 and 111,328 KV tokens. The cache sweep shares one 192-question cohort across its six configurations; the 480-question queue experiment is separate. Goodput counts timely correct targets plus timely background completions per full cell wall-second, including warmup and drain. Background traffic is synthetic, so this metric is not an all-math answer rate.

![Actual paired runs](figures/01_observed_budget_quality.png)

The shorter cap did not solve the background SLO under overload: the six cache-sweep alternatives passed 16/16 intervals at low/medium load but only 0/16 and 4/16 at high load, depending on cache size. The sustained-queue experiment also failed its background deadline checks. Better goodput and SLO feasibility are distinct outcomes.

## 2. Fixed-trace accounting: the 1,536-token action has limited removable output

For each fixed-2,048 target response of length L, define its hypothetical removable tail at budget B as **max(L − B, 0)**. The server-output fraction is the sum of these tails divided by the fixed run's measured target plus background output tokens. This calculation holds generated sequences and background output fixed. It ignores prefill, recomputation, batching, queue dynamics and any changed model output.

At B = 1,536, only **70/627 (11.16%)** of fixed-run targets at the 10% share and **141/1,260 (11.19%)** at the 20% share exceeded the cap. Their entire removable tails total **29,356** and **56,488** tokens, respectively: **0.658% and 1.267% of all server output**, or 6.64% and 6.34% of target output.

The one-third selection quota is large enough to include every long fixed-run response in each panel. Therefore a hindsight selector, sorting by these future tail lengths within each panel, captures all this removable output. This is the exact maximum **within the fixed-trace token accounting and quota**, not the maximum attainable serving improvement. It uses future output lengths unavailable to the deployed controller.

| Fixed-run target share | Queue assignment applied to fixed lengths | Actual random assignment applied to fixed lengths | Expected random assignment at same quota | Hindsight tail selection at same quota |
|---|---:|---:|---:|---:|
| 10% | 0.245% | 0.162% | 0.219% | 0.658% |
| 20% | 0.368% | 0.324% | 0.422% | 1.267% |

All entries are percentages of fixed-run **server output**, not measured policy savings. Expected random selection uses each panel's exact quota fraction; the realized random assignment can differ. The queue policy selected 24 of the 70 long responses and 41 of the 141 long responses, covering **37.21% and 29.02% of removable tail tokens**, respectively. Its gap to hindsight was only **0.413 and 0.899 percentage points of all server output**. Thus selection can improve within this accounting model, while the action itself still acts on a small fraction of output work.

**Figure 2 — Hindsight selection headroom at the existing quota.** Every bar applies an assignment to fixed-run output lengths. The bars do not simulate a serving policy or combine outcomes from different runs.

![Fixed-trace selection accounting](figures/02_selection_headroom.png)

## 3. Actual routing measurements must remain separate

In the **real routing runs**, queue-aware shortening reduced total server output by **0.340% and 0.470%** relative to fixed 2,048, at 10% and 20% target share. Those values differ from the fixed-trace estimates because the alternative runs generated different sequences; the proxy is not a faithful counterfactual replay.

Against matched-quota random shortening, queue-aware goodput changed by **−2.56% and −2.78%**. Eventual accuracy changed by −1.75 points (conditional 95% interval −3.99 to +0.48) and −0.63 points (−2.46 to +1.19). These data show no demonstrated queue-selector advantage; they do not establish inferiority across all workloads. Background SLO checks remained unsuccessful in most intervals. The serving results cannot be explained solely by the number of removed tokens, nor do they justify converting a token fraction into a predicted latency improvement.

## 4. More aggressive caps increase both removable work and exposure of correct answers

Applying smaller hypothetical caps to **every** fixed-run target produces the sensitivity curve below. This is a separate diagnostic from the one-third-quota comparison.

| Hypothetical cap | Server output tail, 10% / 20% shares | Full correct answers exceeding cap, 10% / 20% shares |
|---:|---:|---:|
| 1,536 | 0.66% / 1.27% | 5/627 (0.80%) / 14/1,260 (1.11%) |
| 1,024 | 1.78% / 3.45% | 25/627 (3.99%) / 56/1,260 (4.44%) |
| 768 | 2.70% / 5.23% | 58/627 (9.25%) / 133/1,260 (10.56%) |
| 512 | 4.07% / 8.11% | 124/627 (19.78%) / 307/1,260 (24.37%) |

“Correct answers exposed” means a full output was correct and longer than the candidate cap. It is **not lost accuracy**: the committed summary tables do not reveal whether the correct answer already appeared earlier in the output. A new generation may also behave differently. We therefore do not draw a synthetic accuracy-versus-budget curve or select a winning cap from these values.

**Figure 3 — Post-hoc cap sensitivity.** Lower caps expose more output work and more correct full responses to truncation. Neither curve predicts actual quality loss, GPU savings or throughput.

![Post-hoc budget exposure](figures/03_budget_exposure.png)

## Interpretation and limitations

The findings motivate checking the size and quality sensitivity of a control action before increasing controller complexity. The observed 1,536-token action leaves substantial target output unchanged; at 10–20% target work, even selecting all its long responses changes little of the server's output. However, small output changes can still matter near a queueing threshold, and fixed shortening demonstrably helped in one sustained-queue workload. The evidence supports **limited direct output control**, not a universal impossibility result for adaptive compute.

The quality intervals use 10,000 paired question resamples within panel, conditional on the fitted experiment and observed generations. They omit new-server and new-seed variation, are not adjusted for multiple comparisons, and must not be used as confidence intervals for whole-server goodput. The routing/cache studies have four panels per condition; the queued comparison has ten panels across two allocations. Synthetic background output dominates many conditions. Output tokens are neither FLOPs nor GPU-seconds. This is an exploratory synthesis of previously examined data, not fresh confirmatory evidence.

For future work, require an action to show useful quality/cost headroom, compare any selector against a fixed cap and matched-frequency random selection, and measure whole-server goodput and background SLO together. These results do not currently justify another fine-tuning campaign for the same queue rule, nor establish that a more aggressive cap will succeed.

## Sources and reproduction

- [Capacity/routing study](https://github.com/MuditxGarg/hpml-final-project/tree/6f85f8a/docs/results/2026-12-03-capacity-followup): `targets.csv`, `conditions.csv`.
- [Cache/budget sweep](https://github.com/MuditxGarg/hpml-final-project/tree/6f85f8a/docs/results/2026-12-03-cache-budget-load): `targets.csv`, `conditions.csv`.
- [480-question queued comparison](https://github.com/MuditxGarg/hpml-final-project/tree/6f85f8a/docs/results/2026-12-03-queued-midpoint/followup): `across-session-targets.csv`, `across-session-cells.csv`.

`PROTOCOL.md` records the analysis choices; `evidence/` preserves all six input tables. `analyze.py` produces `results.json`, `selection.csv` and `tail_curves.csv`; `figures.py` produces three PNG/PDF figure pairs. No access to uncommitted logs or additional GPU resources is required.
