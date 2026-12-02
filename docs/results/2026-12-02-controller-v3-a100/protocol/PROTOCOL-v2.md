# Controller v2 (question-aware ladder): frozen live test (written 2026-12-02, before any v2 data)

## Policies (frozen in `policies.json` of this folder; see `freeze.json`)

- **`qkv-ladder` (v2):** the `kv-ladder` KV limits (depth below 0.5, width below 0.8, else `(1,0)`), applied only to questions whose out-of-fold probe gain estimate is at least 0.03258. All other questions get `(1,0)`.
  - The threshold was chosen on the 350 labelled questions outside the test cohort, by the rule in `freeze.json`: the smallest depth share within 0.01 of all-depth accuracy, which is 0.6.
  - It flags 98 of the 150 cohort questions.
- **`qkv-ladder-random`:** the same rules, with 98 cohort questions flagged at random (seed 20261202). This isolates the probe's contribution.
- **Unchanged:** `kv-ladder` and `mix-kv-ladder`, frozen 2026-11-16.
- **Fixed actions:** control, `(1,0)`, `(4,0)` and `(1,2048)`.

Not in v2 (deferred to a later version, issue #30): the memory-predictive term (fluid model), the load trend, extra actions and the harm penalty.

## Data and seeds

- **Cohort:** the 150-question cohort `matched-real-answers-plan-150q-proportional-seed20261119` with its gold answers, background lengths and prompts.
- **Seeds:** 20261701 onwards. They are new, and no threshold was fitted on them.
- **Calibration:** per GPU, the existing calibration of that GPU (`sustained-calibration-a6000-20261128-seed1042`, the 4080's 2026-11-29 recalibration, and the A100's 2026-11-29 calibration). Never pooled.
- **Minimum:**
  - 3 seeds on the GPU used first;
  - priority A6000 (5 seeds if time allows), then the 4080, then the A100.

## Primary metric and pass rule (per GPU and rate)

Primary metric: correct within the loose target, with paired 95% bootstrap intervals over questions from `score`.

- **P1, no loss:** `qkv-ladder` minus every tied best fixed action has an interval that includes zero or lies above it.
- **P2, cheaper:**
  - `qkv-ladder` correct within loose per GPU-second minus that of `kv-ladder` is above zero;
  - and so is `qkv-ladder` minus the best fixed action whenever that action is not `(1,0)`.
- **P3, the probe matters:** `qkv-ladder` minus `qkv-ladder-random` is above zero at the light rate.
  - If P3 fails, the cost saving is credited to answering some questions fast, not to the probe.

v2 passes on a GPU if P1 and P2 hold at both rates. P3 is reported separately. Every result is reported as found, including failures.

## Machine-state rules

As in the cross-GPU protocol: a power check at 10% against the block control; a control background p95 above 1.25 × the median triggers one rerun; KV pinned at 55,664 tokens.

## Addendum, 2026-12-02 (posted on #28 and #30 at 07:17-07:18 UTC; written before any cell of this test was scored or read)

Secondary metric, reported for every entry beside the primary one: **harm to the background stream**, the share of background requests finishing within the tight and the loose target, and background p95, each against the block's control cell. Reason: in the cross-GPU data (2026-11-29/30) entries that tie on target accuracy differ strongly in background attainment, e.g. A100 contended `kv-ladder` 0.134 within tight against 0.394 for `(1,0)`. The primary metric and the pass rules above are unchanged; harm does not enter them.
