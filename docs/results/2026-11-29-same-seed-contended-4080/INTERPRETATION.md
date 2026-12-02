# Same-seed contended rerun and recalibration at the current machine state (RTX 4080 laptop). Interpretation

Hand-written note on the generated `README.md`. Numbers come from three sources:
- `summary.json`: run `same-seed-contended-4080-20261129`, commit `5ffba14`, seeds 20261116 to 20261118, contended rate 2.463 req/s, 3 blocks × 3 cells;
- `calibration.json`: run `sustained-calibration-4080-20261129-seed1042-power175`;
- for comparison, `../2026-11-22-controller-150q-three-seeds-4080/fixed/summary.json`.

Both protocols are in `protocol/` and were written before their runs.

## Same seeds, same traces, current machine state

The background traces of all three seeds are identical to those of the 2026-11-21/22 fixed runs. The SHA-256 of the event lists matches for every seed.

| Entry | 2026-11-22 (about 112 to 125 W) | 2026-11-29 (about 144 to 152 W) |
|---|---|---|
| `(1,0)` correct within loose | 0.684 [0.624, 0.749] | 0.704 [0.642, 0.767] |
| `(4,0)` correct within loose | 0.520 [0.453, 0.584] | 0.693 [0.624, 0.762] |
| `(1,0)` minus `(4,0)` | above zero (see the 2026-11-22 report) | +0.011 [-0.022, +0.044] |

Per seed, `(4,0)`:

| Seed | Preemptions 11-22 | Preemptions now | Correct within loose 11-22 | Correct within loose now | Mean power 11-22 | Mean power now |
|---|---|---|---|---|---|---|
| 20261116 | 5,314 | 2,514 | 60 / 150 | 98 / 150 | 112 W | 151 W |
| 20261117 | 4,745 | 2,639 | 73 / 150 | 105 / 150 | 122 W | 152 W |
| 20261118 | 2,923 | 1,142 | 101 / 150 | 109 / 150 | 121 W | 150 W |

- Background p95 in the `(4,0)` cells was 33.6 to 40.6 s, against 21.9 to 24.1 s for the controls.
- No power flags and no reruns. Thermal throttling was recorded in at most 15% of samples per `(4,0)` cell.

**Answer to the protocol question: the interval includes zero, so the 2026-11-22 width collapse is attributed to the machine state, not to the seeds.**
- With identical traces and questions, `(4,0)` still preempts heavily, but about half as often, and loses far fewer on-time answers.
- "Machine state" bundles GPU power, the server process, the WSL kernel (6.18.54 to 6.18.58) and the code commit (`d1df19b` to `5ffba14`, request path unchanged). This run cannot separate them.
- Power is the largest measured difference.

## Recalibration: background-only capacity barely moved

| | 2026-11-15 | 2026-11-29 |
|---|---|---|
| Idle p95 | 10.46 s | 10.70 s |
| Light rate (rung 1) | 1.231 req/s | 1.260 req/s |
| Contended rate (rung 4) | 2.463 req/s | 2.521 req/s |
| First unstable rung | rung 5, 2.832 req/s | rung 5, 2.899 req/s |

- The background-only calibration selects the same rungs, with rates about 2% higher.
- So the machine-state change shows up mainly when width adds parallel sequences on top of the background, not in background-only latency.
- **A background-only calibration is not enough to detect this change.** The `(4,0)` contended cell is a more sensitive check of machine state.

## What this changes

1. **The load flip of the best fixed action, as reported on 2026-11-22, depends on the machine state.**
   - **Width:** at about 112 to 125 W, `(1,0)` beat width at the contended rate. At about 150 W it does not, on the same seeds and traces.
   - **Depth:** the collapse under contention holds in every 4080 run so far.
2. **The 2026-11-28 and 2026-11-29 4080 runs are consistent with this.** `(4,0)` did not collapse in #11, in its long-phase follow-up, or at a constant contended rate with new seeds. In each case the best fixed action stayed `(4,0)`, and `kv-ladder` tied it.
3. **Reporting rule from here on:** every 4080 result states its mean GPU power and power limit, and results at different machine states are never compared directly.
