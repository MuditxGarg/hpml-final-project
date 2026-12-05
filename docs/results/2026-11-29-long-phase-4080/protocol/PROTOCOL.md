# Issue #11 follow-up: one long contended phase on the RTX 4080 (written 2026-11-28, after #11 was scored, before any data of this run)

**Status of this test:** a new test, designed after #11 failed. It does not replace or rescue #11, which stays reported as a fail. The design follows from the #11 result, which pointed to short phase length as a possible reason `(4,0)` did not collapse. It is therefore reported as a follow-up and labelled as designed after seeing #11.

## Hypothesis, written before the data
- In #11, contended phases lasted 300 to 406 s. `(4,0)` held 0.66 to 0.70 correct within loose in contended phases, against 0.520 under a sustained contended rate (2026-11-22).
- If the collapse needs a sustained contended period, a single 609 s contended phase should bring back the flip:
  - in the light half, depth or width beats `(1,0)`;
  - in the contended half, `(1,0)` beats `(4,0)` and `(1,2048)`.
- A one-signal controller could then beat every fixed action over the whole window.
- If `(4,0)` still holds up in the contended half, the flip needs more than 609 s of contention on this machine state, and that is reported.

## Fixed inputs (as #11 unless stated)
- Cohort `matched-real-answers-plan-150q-proportional-seed20261119` with its gold. Calibration `sustained-calibration-4080-20261115-seed1042`: light 1.2314943584721938, contended 2.4629887169443876 req/s, targets 20.92 / 41.84 s.
- Server: the same running server as #11 (KV 55,664 tokens checked in its log), code commit `5ffba14` (worktree `/root/hpml-run-issue11`, clean).
- **Seeds 20261211, 20261212, 20261213** (unused before).
- **Schedule: `--schedules square --phase-s 609`**. Window 1,218 s, so one light phase of 609 s, then one contended phase of 609 s. 60 s light warm-up as always.
- Entries: control, `(1,0)`, `(4,0)`, `(1,2048)`, `kv-ladder` and `mix-kv-ladder` from `policy-kv-ladder-and-mixture-4080-20261116/policies.json`, unchanged.
- 3 blocks × 6 cells = 18 cells, about 7 h.

## Decision rule (same as #11)
- Primary metric: correct within the loose target over the whole window.
- **Passes** if `kv-ladder` minus the best fixed action (picked in hindsight, with ties requiring a win over every tied action) has a paired 95% bootstrap interval entirely above zero. Otherwise it fails. `protocol/decide.py` from #11 is applied unchanged, with the schedule list restricted to `square`.
- Reported beside it: per phase, the flip pattern (in the light half, `(1,0)` against the better of `(4,0)` and `(1,2048)`; in the contended half, `(1,0)` against both), the tight target, per GPU-second values, `mix-kv-ladder`, preemptions, KV maximum, waiting maximum, background p95 by phase, transport completion and answer validity.

## Machine-state rule (as #11)
- The power check uses a 10% tolerance. A block with a flagged cell, or with a control background p95 more than 25% above the run median, is rerun once with the same seed after the full run. The rerun is used only if it has no flagged cell.
