# Peiyan's contribution: deadline-dependent compute allocation

Placement: insert the following subsections into **Re-measure**, **Quality Check**, and **Explain** in the team's report. Scope: Peiyan's executed direct/deep allocation experiments and their quota audit. These passages do not summarize teammates' experiments.

## Re-measure — Deadline-dependent benefits of load-aware allocation

We evaluated direct versus deep reasoning with Qwen3-1.7B on an RTX A6000 under alternating background load. We compared fixed direct answering, fixed deep reasoning, an executed schedule using advance knowledge of load phases, and matched-random allocation. In the new stage, we additionally evaluated a causal telemetry-based policy. The known-load schedule assigned deep reasoning to low-load periods; it was actually executed on the server, rather than constructed retrospectively from fixed-action outcomes. The telemetry policy used fresh running/waiting measurements and its remaining action quota, without access to future phases or answer correctness. Each adaptive or random policy used exactly 30 deep actions per 60-question panel. Matching action counts controls the number of expensive choices, but does not match realized tokens, latency or GPU cost.

Table 1 reports correct answers delivered within each deadline. In the 180-question discovery study, known-load scheduling delivered 139 correct answers within 30 seconds, versus 128 for matched random: a difference of 11 answers, or 6.11 percentage points. In a different 120-question cohort, the corresponding counts were 90 and 80, a difference of 8.33 points. The direction of the known-load advantage therefore agreed across both cohorts. The realtime policy delivered 85/120 within 30 seconds, compared with random's 80/120, with panel-level net gains of one and four answers. This is a descriptive advantage in one completed stage; independent replication remains incomplete.

**Table 1. Actual correct-by-deadline counts.** Discovery used three 60-question panels; the new stage used two different 60-question panels. The 30-second endpoint was prespecified secondary in discovery and registered as primary before the new stage. Counts are reported within each study and are not pooled. “—” means the policy was not run.

| Policy | Discovery: 30 s, secondary (n=180) | Discovery: 87 s, primary (n=180) | New stage: 30 s, primary (n=120) | New stage: 87 s, secondary (n=120) |
|---|---:|---:|---:|---:|
| Fixed direct | 132 | 132 | 80 | 80 |
| Fixed deep | 109 | 139 | 78 | 96 |
| Executed known-load schedule | 139 | 139 | 90 | 90 |
| Realtime telemetry + quota | — | — | 85 | 85 |
| Matched random | 128 | 137 | 80 | 86 |

Policy ranking changed with the deadline. In the new stage, fixed deep reasoning delivered only 78/120 correct answers within 30 seconds, but 96/120 within 87 seconds, exceeding known-load scheduling's 90 and realtime control's 85. Allocating less deep reasoning can improve timely performance under a tight deadline while sacrificing correctness under a more permissive deadline. These results do not establish a gain in correct answers per GPU-second.

## Quality Check — Matched evaluation and an explicit replication boundary

The new stage used questions absent from the 180-question discovery cohort, frozen policy rules and matched background traffic within panels. The realtime rule selected deep reasoning when the latest fresh telemetry reported no waiting requests and fewer than ten running requests; remaining-quota requirements could override this choice. The running-count threshold was selected using earlier background-only telemetry, not new answer outcomes. We recomputed the counts in Table 1 from preserved per-question records. Both completed realtime panels satisfied the exact deep-action quota.

The registered follow-up was stopped before policy evaluation because one background-load confirmation did not meet the frozen congestion criteria. At ten background requests per second, that confirmation showed waiting in 14% of high-phase samples and 4.03 seconds of sustained waiting, below the required 20% and five seconds. The other confirmation passed. Completion, recovery and background p95 checks passed in these trials; the stop reflected insufficient sustained pressure in one trace. Thus, the second stage produced no policy-evaluation answers, and the third stage was not submitted. This is missing replication, not an observed controller failure. It also shows that the nominal arrival rate alone did not guarantee the intended congestion regime.

The scope remains limited to one model and GPU type, synthetic 512-token background requests, short phases and a small number of independent panels. Although the two cohorts differ, MATH-500 had been explored elsewhere in the project, so this is not an untouched benchmark. The comparison includes fixed direct and fixed deep reasoning but omits fixed width; it cannot establish superiority over the full fixed-action menu. Question-level uncertainty cannot substitute for repeated server runs, and neither equal action counts nor correct-by-deadline counts establish equal compute cost or GPU efficiency.

## Explain — The gap between known load and causal control

These experiments support a conditional scheduling opportunity: with the same number of deep actions, placing them using known load phases produced more timely correct answers than random placement in both observed cohorts. However, advance schedule knowledge is unavailable to the causal controller, and the smaller realtime advantage was observed in only one completed stage. The results identify a gap to investigate, rather than isolate whether its cause is signal quality, the decision rule, timing variation or interactions between requests.

The quota audit narrows one possible explanation without establishing causality. Across 120 realtime decisions, 25 were labeled quota completion; only 16 overrode a natural direct choice, while nine would have selected deep reasoning anyway. The 25 labeled requests had no paired gains or losses in 30-second correctness relative to the known-load schedule. All five realtime losses occurred outside that subset, and four of those questions received the same direct action under both policies. The shortfall therefore cannot simply be counted as five forced-deep mistakes. Earlier choices can still change subsequent queues and generations, and no no-quota ablation was run. The audit does not establish that quota is harmless or predict what removing it would achieve.

**Conclusion for this contribution.** In the evaluated direct-versus-deep action space, executed known-load scheduling showed a tight-deadline advantage over matched-random allocation in two distinct cohorts. A causal telemetry-based policy showed a smaller advantage in one stage, while fixed deep reasoning led at the looser deadline. These findings support deadline-dependent scheduling value, with reliable realtime gains and the effect of removing the quota still unresolved. They establish neither general superiority over fixed strategies nor an impossibility result for load-aware control.

## Evidence references

These links identify the contribution's own evidence; they can be converted to the report's citation style.

- [Detailed results and quota audit](https://github.com/MuditxGarg/hpml-final-project/blob/623beb6/docs/results/2026-12-13-deadline-adaptation/RESULTS.md)
- [Frozen new-stage protocol](https://github.com/MuditxGarg/hpml-final-project/blob/623beb6/docs/results/2026-12-13-deadline-adaptation/PROTOCOL.md)
- [Scored records, qualification audit and terminal accounting](https://github.com/MuditxGarg/hpml-final-project/tree/623beb6/docs/results/2026-12-13-deadline-adaptation/evidence)
- [Count verification script](https://github.com/MuditxGarg/hpml-final-project/blob/623beb6/docs/results/2026-12-13-deadline-adaptation/verify_summary.py)
