# Same-seed contended rerun at the current machine state, RTX 4080 (written 2026-11-29, before the run)

## Why
- At the current state (cells at 145 to 150 W, seeds 20261221 to 20261223), `(4,0)` did not collapse at the contended rate. On 2026-11-22 (cells at about 112 to 125 W, seeds 20261116 to 20261118) it did.
- The recalibration of 2026-11-29 gave almost the same background-only rates as on 2026-11-15: 1.260 and 2.521 req/s, against 1.231 and 2.463. Background-only capacity alone does not separate the states.
- This run removes the seed as an explanation. It uses **the same seeds, traces, questions and rate as 2026-11-22**, so the machine state (power, server process, kernel) and the code commit are the only differences.

## Fixed inputs
- Seeds **20261116, 20261117, 20261118**, constant contended rate 2.4629887169443876 req/s (the 2026-11-15 calibration, as on 2026-11-22). Same plan, gold, lengths and prompts.
- Entries: control, `(1,0)` and `(4,0)`. That gives 3 blocks × 3 cells, about 3.3 h.
- Code `5ffba14` and the same server as #11 (KV 55,664 tokens). The constant-rate trace path is unchanged between `d1df19b` (2026-11-21/22 fixed runs) and `5ffba14`. The background trace of each seed is checked to be identical (sha256 of the trace file contents' events) before scoring.

## Questions
1. Same seeds, current state: does `(1,0)` minus `(4,0)`, correct within loose, have a 95% interval above zero, as on 2026-11-22?
   - If not, the 2026-11-22 width collapse is attributed to the machine state, not to the seeds.
   - If yes, the 20261221 to 20261223 result is attributed to seed variation.
2. Descriptive, per cell, against the same seed on 2026-11-22: `(4,0)` preemptions and correct within loose. The two runs are put side by side, never pooled.

## Machine-state rule
- As for #11.
