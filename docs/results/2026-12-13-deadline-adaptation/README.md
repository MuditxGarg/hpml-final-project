# What LATTE's experiments support

**Team results synthesis — December 14, 2026 (experiments through December 13).** Start here for the report narrative; [RESULTS.md](RESULTS.md) contains the latest detailed results and quota audit. The [frozen protocol](PROTOCOL.md) records the design before the confirmatory series. These are complementary studies, not a single pooled benchmark.

## Report and presentation inserts

Peiyan’s contribution to **Re-measure, Quality Check, and Explain**:

- [Report-ready English paragraphs and results table](REPORT_INSERT.md)
- [Three slide inserts with speaker notes and limitation footers](PPT_COPY.md)

These inserts cover the executed deadline-adaptation experiments and quota audit only; they do not summarize teammates’ experimental conclusions.

## Main report argument

**Load-aware allocation has a conditional, deadline-dependent opportunity; converting that opportunity into a reliable online controller remains unresolved.** We have evidence of useful scheduling under known load, evidence that some proposed actions have poor quality/cost tradeoffs, and evidence that the workload must itself be qualified before interpreting a controller comparison. We do not establish that all controllers fail, nor that our controller beats every fixed strategy.

## Experiment ledger and insights

| Experiment | Observed result | Insight and defensible claim |
|---|---|---|
| Paired rescue: 500 questions, 1,500 first responses, 3,000 rescue actions | Short repair fixes 2/433 errors and damages 1/1,067 correct answers; deep restart fixes 186/433 and damages 101/1,067. Mean extra output: 217 vs 1,720 tokens. | Deep restart improves accuracy (71.13% to 76.80%) but lowers correct/output-token efficiency by 68.07%. The tested short-repair action mostly fails to deliver a new answer. This does not rule out other correction designs. |
| Nested question-grouped rescue gate, offline | Cost-aware gate always keeps the first answer. Quality-only gate gains 4.40 pp but reduces output-token efficiency by 58.87%. | Predicting an error is insufficient: predict repair minus damage and price the action. Exact hindsight improves token efficiency only 0.145% on this realized table; this is NOT a population or GPU-cost bound. |
| Earlier work/quality analysis ([PR #61](https://github.com/MuditxGarg/hpml-final-project/pull/61)) | In one sustained-queue comparison, cap 2048→1536 reduces target output by 8.36%; observed whole-server goodput rises 7.14%, with timely correct answers 257→266. | Shorter computation can improve service, but this fixed-cap comparison does not show that adaptive selection adds value. Fixed-trace tail accounting is explicitly hypothetical, not measured speedup. |
| Initial known-load study: 180 questions | 15 cells complete; no sampled waiting and all target responses finish within 30 s. | An intended “high load” label is not enough. Preserve this as a low-contention result, not a congested-routing confirmation. |
| Pressure-qualified discovery: same 180-question cohort | Known-load gives 139/180 correct within 30 s vs random 128, direct 132, deep 109. | Matching the number of deep actions exposes a scheduling benefit under this workload. The 30 s endpoint was prespecified secondary; 87 s remained primary. |
| New Stage 1: different 120-question cohort | At the newly preregistered 30 s primary deadline: known-load 90, realtime 85, random 80, direct 80, deep 78. At 87 s: deep 96, known-load 90, realtime 85. | Known-load vs random has the same direction across the two cohorts. Realtime shows a smaller benefit in one stage. Policy ranking changes with the deadline. |
| Stage 2 replication and Stage 3 | One congestion confirmation fails (14% waiting / 4.03 s vs required 20% / 5 s); no Stage 2 policy answers. Stage 3 not submitted. | Replication is incomplete, not a negative realtime-controller result. Nominal arrival rate did not guarantee the frozen congestion condition. |

## Latest paired counts: real serving measurements

| Study / deadline | Fixed direct | Fixed deep | Known-load | Realtime + quota | Matched random |
|---|---:|---:|---:|---:|---:|
| Discovery, 30 s (secondary), n=180 | 132 | 109 | **139** | Not run | 128 |
| Discovery, 87 s (primary), n=180 | 132 | **139** | **139** | Not run | 137 |
| New Stage 1, 30 s (primary), n=120 | 80 | 78 | **90** | 85 | 80 |
| New Stage 1, 87 s (secondary), n=120 | 80 | **96** | 90 | 85 | 86 |

Known-load is a real executed schedule with future phase knowledge, **not an optimal oracle**. Realtime observes fresh running/waiting telemetry and remaining quota, not future phases. Every adaptive/random panel uses exactly 30 deep actions among 60 targets. “Matched” means equal action counts, not equal realized tokens, elapsed time or GPU cost. Correct-by-deadline counts are not GPU-second efficiency. Background constraints and whole-cell measures must be reported separately.

At 30 s, known-load minus random is +6.11 pp in discovery and +8.33 pp in Stage 1. Realtime minus random is +4.17 pp in Stage 1 (panel net gains +1 and +4). Do not present the ratio of these two Stage 1 gains as a stable “50% retention” estimate.

## What the forced quota tells us

25 realtime decisions were labeled quota completion; only 16 actually overrode a natural direct choice. The other 9 would already have selected deep. The 25-request subset had no paired timely-correct gains/losses against known-load. All five realtime losses against known-load occurred outside it, and four used the same direct action in both arms. Thus “forced deep decisions caused the five losses” is unsupported. Removing quota was not tested; indirect queue effects remain possible. A no-quota outcome cannot be reconstructed causally by substituting outcomes from another run.

## Suggested report structure

1. **Action quality and cost:** rescue results explain why adding a predictor cannot rescue an action table with little useful efficiency headroom.
2. **Serving opportunity:** actual cap comparisons show that work reduction can matter, while background-only feasibility checks prevent attributing every SLO failure to target reasoning.
3. **Conditional scheduling benefit:** known-load versus matched random isolates an opportunity within a fixed action mix, conditional on the tested workload.
4. **Deployment gap and limitations:** causal realtime control has suggestive single-stage results, incomplete replication, quota constraints and a missing fixed-width baseline.

### Paragraph suitable for the project report

> In the evaluated direct-versus-deep action space, load-aware allocation was beneficial under a tight response deadline but did not uniformly dominate fixed reasoning. An executed schedule using known load phases improved 30-second correctness over matched-random allocation in two distinct question cohorts. A telemetry-only policy with an exact action quota showed a smaller advantage in one 120-question stage; its independent replication did not reach policy evaluation because a prespecified congestion confirmation failed. Fixed deep reasoning achieved the highest 87-second correctness in that stage. These findings support a conditional scheduling opportunity and identify a gap between schedule knowledge and deployable control, rather than establishing general controller superiority or impossibility.

## Boundaries and next work

- One model (Qwen3-1.7B), A6000 for the recent series, synthetic 512-token background, few independent panels and repeatedly explored MATH-500. Different cohorts are not an untouched benchmark.
- Recent comparisons omit the project's strong fixed-width strategy. They cannot support “beats the best fixed strategy” across the full action space.
- Conditional question-bootstrap intervals are not independent server-run uncertainty. Do not pool discovery and confirmation to manufacture replication.
- The registered series stopped; both allocations ended and used 4,736 GPU-allocation seconds total. No extra stage or replacement job was launched.
- Wayne's proposed generation-time early stopping is complementary: it changes when to stop an answer, while this study allocates direct/deep actions before generation. It remains a proposal until measured.
- If further controller experiments are undertaken, first register reproducible workload qualification across background traces, then repeat the frozen causal rule and include fixed width. Treat any no-quota ablation as a new experiment. Existing findings are already suitable for a qualified project conclusion.

## Reading and evidence

- [Detailed recent findings and quota analysis](RESULTS.md)
- [Paired short-repair/deep-restart results](PAIRED_RESCUE.md)
- [Offline net-benefit gate and hindsight limitations](RESCUE_GATE.md)
- [Earlier work/quality results and figures](../2026-12-08-controller-work-quality/README.md)
- [Wayne's burst-interference feasibility study](../2026-12-09-burst-interference/README.md)
- [Compact evidence](evidence/): scored request/cell tables, paired summaries, qualification audit, terminal series state and raw-artifact hash manifest. Full generated answers and server logs remain in the local experiment archive; this package does not pretend to contain the full raw corpus.

The two rescue reports are preserved snapshots with their original local reproduction instructions; their referenced raw files are not bundled here. The experiment runner and frozen protocol accompany this branch. `verify_summary.py` checks the published count table against committed per-question evidence.
