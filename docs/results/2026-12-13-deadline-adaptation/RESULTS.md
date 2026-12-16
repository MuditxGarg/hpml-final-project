# Deadline-dependent adaptive reasoning: findings and replication boundary

## Scope and execution

The bounded series ended under its prespecified stop rule. Stage1(job14400737) completed two matched60-question panels and all12 cells. Stage2(job14402273) completed background qualification but failed one of its confirmation checks, so it generated no policy-evaluation answers. Stage3 was not submitted. Both allocations ended normally, and all GPUs were released. Total allocated time was4,736seconds (1h18m56s), including preparation and calibration, below the authorized6-hour maximum. Unused authorization is not a reason to bypass the registered stop rule.

## What was actually measured

| Study / policy | Correct within30s | Correct within87s |
|---|---:|---:|
| Earlier discovery, fixed direct |132/180|132/180|
| Earlier discovery, fixed reasoning |109/180|139/180|
| Earlier discovery, schedule-aware |139/180|139/180|
| Earlier discovery, matched random |128/180|137/180|
| New Stage1, fixed direct |80/120|80/120|
| New Stage1, fixed reasoning |78/120|96/120|
| New Stage1, schedule-aware |90/120|90/120|
| New Stage1, realtime quota |85/120|85/120|
| New Stage1, matched random |80/120|86/120|

The earlier180-question study is discovery evidence:30s was its prespecified secondary endpoint. The new series explicitly promoted30s to primary BEFORE running, and selected120 different questions for Stage1. Do not pool the studies into an untouched confirmatory sample. The nominal240-question confirmatory design was not completed: the second120-question cohort was never evaluated.

The schedule-aware30s advantage over matched random had the same direction in both cohorts: +11/180 (+6.11pp) in discovery and +10/120 (+8.33pp) in Stage1. It is a realized online policy with prior knowledge of load phases, not an optimal oracle. The realtime policy in Stage1 gained5/120 (+4.17pp) over random, with panel-level net gains+1 and+4. This is suggestive partial retention, not an independently replicated realtime-controller benefit.

At87s, fixed reasoning scored96/120 in Stage1, above schedule-aware90 and realtime85. Thus the ranking depends on the deadline, and reducing expensive reasoning can trade eventual/loose-deadline accuracy for timely performance. The data do not support a blanket claim that adaptive strategies dominate fixed ones, or that fixed strategies always win. These comparisons include fixed direct and fixed reasoning only, not the project's strong fixed-width action; they cannot establish superiority over every fixed action in LATTE.

## Why independent repetition stopped

Stage2's first passing candidate was10 background requests/s. Screening showed positive waiting in56% of high-phase samples, with22.18s of sustained waiting. Confirmation0 showed14% and4.03s, below the frozen20% and5s criteria; confirmation1 showed70% and17.13s and passed. Coverage, recovery, completion and background30s p95 checks passed throughout these three trials. This was insufficient sustained pressure in one trace, not a service outage, deadline failure or failed controller.

The two confirmation traces demonstrate that nominal rate alone did not guarantee the prespecified congestion condition. Different arrival/prompt samples and serving variation were not separately isolated. The failure is fairly near the arbitrary operational thresholds; do not describe it as a fundamental infeasibility theorem. Preserving the stop decision avoids silently relaxing inclusion criteria to obtain favorable policy results. No claim about Stage2 realtime accuracy is possible because no such run occurred.

## What quota did, and what cannot be inferred

Both Stage1 realtime cells used exactly30 reasoning actions.25 decisions were labeled quota completion (6 and19); recomputing the frozen signal rule shows16 genuinely overrode a natural direct choice, while9 would have chosen deep anyway.10 labeled decisions arrived in high phases and15 in low phases. Forced completion can concentrate expensive requests late in a block, so its workload effect matters.

However, the25 labeled requests had no paired correct-by30s gains or losses versus the schedule-aware arm. All five realtime losses versus schedule-aware occurred outside that subset. Four of those five questions received the same direct action in both arms. One received direct under realtime but deep under schedule-aware. These facts rule out a simple accounting explanation that all five losses were forced-deep mistakes, but they do not prove quota harmless: earlier choices can alter later queues and generated sequences.

A no-quota counterfactual was not run. Selected subgroup comparisons and substituting fixed-cell outcomes are not causal estimates of removing the quota. Keep the findings specific to this exact-quota, running-count threshold rule.

## Project-ready conclusion

“In the evaluated direct-versus-deep action space, the value of load-aware allocation depended on the response deadline. Scheduling reasoning into known low-load periods improved30-second correctness over matched-random allocation in two distinct question cohorts, while fixed deep reasoning remained competitive or better under the looser87-second deadline. A causal telemetry-based rule recovered part of the tight-deadline advantage in one120-question stage, but independent replication did not proceed because the workload failed a preregistered congestion confirmation. We therefore report a conditional scheduling benefit and an unresolved gap between schedule knowledge and deployable control, rather than general controller superiority or impossibility.”

## Limits and next valid step

One model, one GPU type, synthetic512-token background, short phases, few independent panels and previously explored MATH-500 limit external validity. Question-bootstrap intervals are not run-level uncertainty. No speedup claim follows from answer counts or token savings. Current results are sufficient for a qualified empirical finding, not a conclusive positive/negative theorem.

To strengthen the deployable-controller claim, a NEW registered protocol should target a reproducible congestion region across a bank of background-only traces, with calibration uncertainty reported, rather than requiring one fortunate trace or silently changing this study's rule. Then repeat the frozen realtime policy on the remaining untouched-by-this-series evaluation cohort and include fixed width if claiming best-fixed superiority. Such a revision is a new experiment; no replacement or extra job was launched here.

## Evidence

series-state.json records both terminal allocations and the stop decision. Raw answers, request timestamps, decisions and telemetry are under results/job-14400737 and results/job-14402273. analyze_quota.py reproduces the Stage1 tables; quota-analysis/qualification-audit.json independently recomputes all qualification decisions; raw-sha256.json preserves artifact hashes. The previous discovery report is in the sibling pressure-qualified-20261213/analysis directory. STAGE1.md retains the earlier interim analysis; this report supersedes its pending-stage status.
