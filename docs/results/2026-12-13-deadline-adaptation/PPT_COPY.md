# Peiyan's contribution: three slide inserts

Use these within MUDIT's existing **Re-measure → Quality Check → Explain** sections. On-slide text is separated from speaker notes. This is English slide copy, not a new standalone deck.

## Re-measure slide

### Title
Scheduling value depends on the response deadline

### On-slide content
Qwen3-1.7B · RTX A6000 · matched direct/deep allocations

| Policy | Discovery: correct ≤30 s /180 | New stage: correct ≤30 s /120 | New stage: correct ≤87 s /120 |
|---|---:|---:|---:|
| Fixed direct | 132 | 80 | 80 |
| Fixed deep | 109 | 78 | **96** |
| Known-load schedule | **139** | **90** | 90 |
| Realtime + quota | — | 85 | 85 |
| Matched random | 128 | 80 | 86 |

- Known-load vs random: **+6.11 pp** and **+8.33 pp** at 30 s.
- Realtime vs random: **+4.17 pp in one completed stage**.
- At 87 s, fixed deep leads in the new cohort.

**Footer:** 30 s: discovery secondary, new-stage primary. Adaptive/random policies use equal deep-action counts. Fixed width not tested. Counts are not GPU-efficiency results.

### Speaker notes
“The known-load schedule actually ran on the server. It used knowledge of upcoming load phases; it is not a hindsight composite. Each adaptive or random panel had 30 deep actions among 60 targets. Its advantage over random had the same direction in two different cohorts. The realtime policy shows a smaller observed gain, but only one evaluation stage completed. The 87-second column shows why the deadline is part of the finding: deep reasoning recovers more correct answers when given more time.”

## Quality Check slide

### Title
The realtime result has a clear replication boundary

### On-slide content
**Completed evidence**
- New cohort and frozen rule; threshold chosen from prior background telemetry.
- Matched background traffic and equal deep-action counts.
- Published counts reproduced from per-question records.

**Replication stopped before policy evaluation**
- One confirmation: **14% waiting / 4.03 s sustained waiting**.
- Required: **≥20% / ≥5 s**.
- No Stage 2 policy answers; Stage 3 not run.

**Footer:** One model/GPU type; synthetic background; few independent panels; repeatedly explored MATH-500. No fixed-width baseline or demonstrated GPU-efficiency gain.

### Speaker notes
“We followed the predefined stop rule instead of changing the workload criteria after seeing results. The failed check was insufficient sustained congestion in one background trace, not a failed controller run. Other completion, recovery and background latency checks passed. Therefore, the correct wording is incomplete replication. Our claim remains conditional on the completed workloads. Different question cohorts do not provide a large number of independent serving repetitions.”

## Explain slide

### Title
Known-load opportunity remains ahead of validated realtime control

### On-slide content
- **Opportunity:** known-load scheduling beats matched random at the tight deadline in both observed cohorts.
- **Deployment gap:** realtime control has a smaller single-stage gain; its cause is not isolated.
- **Quota audit:** 25 completion labels, **16 actual overrides**; all five losses vs known-load occur outside the labeled subset.
- **Unresolved:** no no-quota ablation; indirect queue effects remain possible.

**Takeaway:**
“Known-load scheduling showed a tight-deadline benefit over matched-random allocation, while reliable gains from causal realtime control remain unconfirmed.”

### Speaker notes
“Four of the five realtime losses against known-load used the same direct action in both arms. We therefore cannot simply attribute the difference to forced deep choices. That also does not prove quota is harmless, because earlier decisions affect later queue states. We have a conditional positive result for scheduling and a clear boundary on what we can claim about an implementable controller. This contribution does not establish that adaptation always wins or that fixed strategies always win.”

### Source footer for all three slides
Peiyan et al., deadline-adaptation experiments, `docs/results/2026-12-13-deadline-adaptation/` (frozen protocol, scored outcomes and quota audit).
