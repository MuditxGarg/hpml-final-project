# Deadline-aware allocation: bounded confirmatory series

## Research question and authorization

Can a causal server-state rule retain the tight-deadline benefit suggested by a schedule-aware diagnostic, at the same number of reasoning actions? What workload boundary limits this benefit? The preceding 180-question experiment is discovery evidence only. This series promotes its prespecified secondary30s endpoint to a NEW primary endpoint; no retrospective relabeling of the old study.

Authorized: school free cluster, one A6000 at a time, at most3 GPU allocations, each <=7200s, cumulative <=21600 allocated GPU-seconds including setup/calibration/scoring. No replacements/requeue/paid compute. Stop on allocation failure or incomplete paired experiment. Later stages may be submitted serially by a lightweight bounded coordinator; never overlap GPU allocations.

## Frozen model and design

Reuse Qwen3-1.7B pinned revision, FP16,64 max sequences,8192 context,.70 GPU memory utilization and disabled prefix caching. One direct2048-token answer or one2048-thinking+128-final answer. Six cells per panel: background-only, fixed-direct, fixed-reasoning, schedule-aware (known-load), realtime-quota, and matched-random. Every adaptive/random cell receives exactly30 deep actions among60 targets. Realtime quota overrides are logged; their impact is reported.

Realtime policy sees only the latest completed metrics sample (age <=2.5s), current running/waiting counts and its remaining quota. Deep if waiting==0 and running<threshold; otherwise direct. Missing/stale signal defaults to direct unless quota completion requires deep. It cannot read scheduled phase, future arrival times, question outcomes or question difficulty. Threshold is frozen before new allocations, selected to minimize balanced high/low classification error using ONLY previous job14399628 background qualification telemetry (high20–70s; settled low100–120s). Search integer running thresholds1..64; ties choose smaller threshold. This trains state detection, not answer outcomes.

Select240 deterministic questions from the320 absent from the two preceding180-question policy studies. Stages1/2 use disjoint120-question cohorts (two60-question panels each). These questions may have appeared in other project studies, so do not call them an untouched benchmark. Background prompts exclude all240 targets. Stage3 reuses stage1 questions with fresh seeds to assess workload sensitivity, and is not pooled as independent questions.

## Stage sequence and decision rules

Stage1: qualified1rps low / selected high, alternating50s phases,200s measured window,20s warmup. Two panels with opposite phase order. Six policy/control cells use frozen rotated orders, not outcome-based order choices.

Stage2: repeat standard waveform on the other120 questions with new arrival and decoding seeds. Run regardless of positive/negative Stage1 outcome, provided Stage1 completed with valid pressure and feasible background controls. The same frozen realtime threshold remains; no quality-based tuning.

Stage3: after BOTH standard stages, compute pooled schedule-aware minus matched-random30s accuracy. If >=3 percentage points AND positive in each stage, run eight25s phases (same overall200s duration, same mean offered background rate; target counts8,7,7,8,8,7,7,8, evenly spaced within each phase so each load receives exactly30 targets) to challenge response speed. Otherwise run constant low1rps to test whether the apparent effect is predominantly answer allocation rather than load timing. Schedule-aware then retains a nominal hidden alternating assignment; all traffic is low. This is an explicitly conditional mechanistic stage, not independent confirmation of the selection rule. Report the branch and all earlier outcomes.

If qualification fails, no matched experiment starts. If standard evaluation background controls have no meaningful measured pressure (each panel must contain at least one high phase with >=20% positive waiting samples and >=85% sample coverage), or any control background interval exceeds30s, stop the series as regime qualification failure. Do not discard affected results or search again. Valid standard stages continue even if a particular answering policy violates the background deadline; that policy cannot claim constrained superiority.

## Calibration, time and evidence

Use the prior background-only qualification ladder4,6,8,10,12,16rps, low1rps, first passing candidate, two fresh confirmation seeds per allocation. No target quality guides calibration. Stage3 constant-low still records qualification but only evaluates constant low; if none qualifies, stop as specified. Reserve time for two complete six-cell panels. Per-request120s observation, all latencies start at original offer; failures count. No panel starts unless every cell's worst-case bound fits before allocation start+6900s.

Main outcome: correct MATH answers within30s per offered target. Main contrasts: realtime vs matched-random, schedule-aware vs matched-random; report both fixed actions separately and test-set best-fixed only as descriptive.87s accuracy, eventual accuracy, tokens, full-cell goodput, background30s p95, queue telemetry, selected deep counts and signal age are secondary. Background must pass separately; token savings are not GPU savings. Account both full allocation seconds and full-cell elapsed seconds.

Report every panel and stage, paired gains/losses and pointwise conditional question-bootstrap intervals. Treat server runs/panels as the replication units; four standard panels do not warrant robust asymptotic run-level claims. Do not claim equivalence from nonsignificance. A useful finding can be a replicated conditional benefit, a gap between schedule-aware and causal control, or a failure to establish a benefit with explicit uncertainty. No universal optimality/impossibility theorem follows.

## Theory linkage

If the best action's conditional utility rarely changes, a state-dependent policy has limited opportunity. An exogenous-context oracle gap E[max_a u(s,a)]-max_a E[u(s,a)] formalizes this only for additive rewards with action-independent states. Actual queue states are endogenous, so phase-wise hindsight is a diagnostic, not a serving upper bound. Our realized schedule-aware arm avoids combining incompatible counterfactual traces; it remains one restricted policy, not an optimal oracle.
