# 4080 recalibration at the current power state (written 2026-11-29, before the run)

- Why: the constant contended rerun of 2026-11-29 showed the machine state changed. Cells ran at 145 to 150 W against a 175 W limit, where the 2026-11-15 calibration and the 2026-11-22 runs were at about 112 to 125 W. At the old contended rate, `(4,0)` no longer collapses.
- What: the sustained calibration with exactly the 2026-11-15 settings and seed 1042:
  - reference budget 1024;
  - fractions 0.3, 0.5, 0.7, 0.85, 1.0, 1.15 and 1.3;
  - anchor burst 64;
  - 24 idle reps;
  - 60 s warm-up and 180 s duration;
  - target multipliers 2 and 4;
  - the same stability rule.
- Server and code: the same server (KV 55,664 tokens) and commit `5ffba14`.
- Use:
  - The new light and contended rates and targets are whatever the rule selects. They are recorded as the 4080 calibration **for this power state**; the 2026-11-15 one stays for the old state. Rates are never picked by hand.
  - Any later 4080 comparison at these rates gets its own protocol, written before its data.
  - Results at the two power states are never pooled.
