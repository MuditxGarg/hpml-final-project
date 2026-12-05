# Constant contended rate at the current GPU power state, RTX 4080 (written 2026-11-29, before any data of this run)

## Why
- In #11 and its follow-up, with cells at about 134 to 144 W, `(4,0)` did not collapse in contended phases of up to 609 s. It had 29 to 1,755 preemptions per cell.
- At a constant contended rate on 2026-11-22, with cells at about 107 to 125 W, `(4,0)` reached 0.520 correct within loose, with 2,923 to 5,314 preemptions.
- This run asks whether the constant-rate contended result holds at the current machine state. It separates "the collapse needs longer than 609 s of contention" from "the collapse depends on the power state".

## Fixed inputs
- Same cohort, gold, calibration, server (KV 55,664 tokens) and commit `5ffba14` (clean worktree `/root/hpml-run-issue11`) as #11.
- **Constant contended rate only:** `--rates contended=2.4629887169443876`.
- **Seeds 20261221, 20261222, 20261223** (unused before).
- Entries: control, `(1,0)`, `(4,0)`, `(1,2048)`. No policies. 3 blocks × 4 cells, about 4.5 h.

## Questions
1. **Does the contended-rate pattern of 2026-11-22 hold?** It holds if `(1,0)` minus `(4,0)` and `(1,0)` minus `(1,2048)` both have paired 95% intervals above zero, for correct within loose. Otherwise it is reported as not holding at this power state, with the intervals.
2. **Mechanism, descriptive only:**
   - `(4,0)` preemptions, KV maximum and waiting maximum per cell;
   - background p95;
   - mean GPU power and throttle reasons per cell, against the 2026-11-22 contended cells.
3. **Not compared directly:** values from 2026-11-22 are a different machine state and are only put side by side, never differenced.

## Machine-state rule
- As for #11: a 10% power check against the block control, and a control background p95 above 1.25 × the run median. A flagged block is rerun once with the same seed.
