# Known-load switching: frozen online comparison

Prepared before allocation on December 12, 2026. User authorizes one free single-GPU allocation, at most 120 minutes including setup; no automatic replacement or requeue.

## Question and estimand
Does perfect knowledge of an exogenous low/high arrival schedule help a predeclared two-action policy relative to fixed actions and an exact-quota random policy? This tests a restricted, realizable policy, not an optimal dynamic oracle or a universal impossibility claim.

Use pinned Qwen3-1.7B on one RTX A6000. Actions: one direct answer (EOS-aware 2048 cap), or one reasoning attempt (2048 thinking budget plus the repository's 128-token finalization). Known-load policy uses reasoning in light phases and direct answers in high phases. This mapping is frozen from the original hypothesis, not fitted to new outcomes. Fixed-direct is the prespecified primary baseline; fixed-reasoning and a test-set best-fixed descriptive envelope are also reported. No test-selected fixed action is labeled deployable.

## Workload
Select 180 unique questions deterministically from the existing 500-question input, without looking at correctness. Three disjoint panels of 60, with fixed seeds 2026121201–2026121203. MATH-500 has been explored previously; this is not an untouched benchmark. Seeded background prompts are selected only from the other 320 questions. Synthetic background uses 512 generated tokens, ignore_eos, and non-thinking prompts.

Calibrate once with 64 concurrent background requests of 512 tokens. C=64/last-completion-time is a finite-burst throughput proxy, NOT sustainable capacity. Use light=0.25C and high=0.85C; never tune them after evaluation outcomes. A background-only control establishes observed feasibility. A failed calibration (transport failure) aborts the study.

Each cell: 20-second light warmup, four 50-second measured phases, then at most 120-second drain. Panel 2 starts high; panels 1 and 3 start low. Each phase receives 15 evenly spaced targets in a seeded question order, for 60 offers. Identical timestamps, questions, decoding seeds and background payloads across each panel's conditions. Known-load uses 30 reasoning actions; randomized mixing assigns exactly 30 independently of arrival phase. Record actual per-request actions.

Five conditions: background-only, fixed-direct, fixed-reasoning, known-load, matched-random. Rotate a frozen five-condition ordering across panels; wait for idle between cells. Preserve unfinished panels but exclude them from complete paired comparisons. Start no panel unless its conservative full execution bound fits before the internal deadline (allocation start +6900s). Slurm hard limit 7200s, one GPU, no requeue. Report realized hardware, software and server configuration; cross-study hardware/software comparisons are not causal.

## Outcomes and inference
Primary: correct target answers within 87 seconds from ORIGINAL offer, per measured offer, known-load minus fixed-direct. Secondary: difference versus matched-random and fixed-reasoning; eventual accuracy; measured target/output tokens; measured-phase background nearest-rank p95 with failures at infinity and 30-second deadline; background timely fraction; request dispatch lag; waiting/running/KV telemetry. Also report target 30-second attainment as sensitivity, not a replacement primary endpoint.

Whole-cell timely delivery rate uses timely correct targets plus timely background completions over full cell elapsed seconds including warmup and drain; report actual allocation GPU-seconds separately. No token-based GPU attribution. A policy is not a constrained success if background interval checks fail.

Report each independent panel separately. Question-bootstrap intervals, if provided, are conditional on observed runs and do not estimate server-run uncertainty. With at most three panels, do not claim equivalence or absence of meaningful gains merely from nonsignificance. A 5% relative delivery-rate gain is an exploratory practical-reference threshold, not a powered equivalence test. Phase-wise fixed-action differences diagnose possible crossing but are not a realizable oracle estimate. Low/high outcomes include carryover.

## Decision
Known-load wins with acceptable quality/background outcomes: investigate implementable load prediction/control. Known-load does not win but fixed actions cross substantially: investigate carryover and the frozen mapping, not universal failure. Little action crossing and imprecise/no gains: report restricted evidence and uncertainty. All background controls infeasible: diagnose regime; do not claim the comparison disproves routing.
