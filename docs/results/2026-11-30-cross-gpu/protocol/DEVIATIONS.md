# Deviations from the cross-GPU protocol

- **2026-11-29, A100, before any A100 matched data:**
  - The standard ladder (fractions 0.3 to 1.3 of a 2.98 req/s anchor) gave no contended or light rate. Every rung was stable, and the top rung reached p95 1.50 × idle (contention needs p95 above 2 × idle, the tight target). The rule said "extend or refine the ladder".
  - Rates are not picked by hand. The calibration is repeated with the **same rule, seed, anchor burst and settings**, and with the fraction list extended to 0.3, 0.5, 0.7, 0.85, 1.0, 1.15, 1.3, 1.6, 2.0, 2.4, 2.8, 3.2, 3.6 and 4.0 (it still stops after the first unstable rung).
  - The first attempt is kept as `a100-calibration.unfinished-*` and reported.
  - Applies to any GPU where the standard ladder selects no rate. A GPU where it does select rates (4080, A6000) keeps its calibration.
