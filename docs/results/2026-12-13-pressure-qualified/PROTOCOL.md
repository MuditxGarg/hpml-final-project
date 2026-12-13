# Pressure-qualified known-load comparison

Prepared December 13, before new GPU allocation. Extends the December 12 protocol: same model, single A6000 server settings, 180-question cohort, three possible matched panels, actions, deadlines and primary comparison. This is reuse of previously explored questions, not independent benchmark confirmation. No new allocation without the user's fresh authorization.

## Correct the failed pressure manipulation

The prior 0.86/2.92 rps workload produced no sampled waiting. Replace finite-burst rate calibration with a prespecified background-only qualification. Background remains synthetic 512-token completions. Low arrival rate is 1 rps. Screen high rates 4, 6, 8, 10, 12, 16 rps in ascending order with one common seed. Each screen has 20 seconds warmup, 50 seconds high load and 50 seconds recovery. Failures and original-offer latency remain counted.

Accept a screen only if all hold:
- At least 43 valid one-second waiting-gauge samples in each 50-second measured phase.
- Waiting is positive in at least 20% of high-phase samples, with a positive stretch spanning at least five seconds and no telemetry gap over 1.75 seconds.
- At least eight samples in the final ten recovery seconds, at least 90% showing zero waiting.
- All requests complete, and nearest-rank background p95 <=30 seconds in BOTH measured phases.

Take the first passing rate and confirm it on two fresh arrival seeds. Both must pass the same criteria. If confirmation fails, stop; do not search further to obtain a favorable comparison. If no candidate qualifies, report qualification failure. Neither action quality nor evaluation outcomes enter this selection.

Qualification is bounded to 1,800 seconds and must reserve 4,030 seconds for two whole evaluation panels. Each trial needs a 300-second remaining bound. Evaluation retains its whole-panel time guard. Allocation has a 7,200-second hard limit and internal stop at 6,900 seconds. No automatic requeue, replacement or extension.

## Evaluation and interpretation

After qualification, freeze rates, run seeds 2026121301–2026121303 and the existing five conditions; complete as many whole panels as fit. Record all attempted screens and confirmations, not just the selected rate. The three panels reuse the previous cohort partition; only arrival and decoding seeds change. Report observed control waiting/recovery in evaluation too: passing qualification is not proof the pressure manipulation transferred to every panel. No pressure in evaluation means the mechanism still was not tested, regardless of a numerical policy gain.

If background controls fail the deadline, distinguish constrained infeasibility from selection performance. Prescribed target deadline remains87s, background30s; target30s is secondary. No post-hoc deadline adjustment. No nonsignificant result is treated as proof of equivalence. Independent server-run uncertainty remains limited with at most three panels.
