# Issue #11: time-varying load on the RTX 4080 laptop. Interpretation

Hand-written note on the generated `README.md` in this directory. Every number below is copied from `summary.json` or `decision.json` here, produced by the logged run `issue11-time-varying-4080-20261128` (commit `5ffba14`, 6 blocks × 6 cells, status `complete`). The protocol and the decision script were written before the run and are in `protocol/`.

## Setup

- 150-question proportional cohort.
- Seeds 20261201 to 20261203.
- Two background schedules over a 1,218 s window, each switching between the frozen light rate (1.231 req/s) and contended rate (2.463 req/s):
  - `step`: light, contended, light, in 406 s phases;
  - `square`: alternating 300 s phases, starting light.
- Entries:
  - control;
  - `(1,0)`, `(4,0)` and `(1,2048)`;
  - `kv-ladder` and `mix-kv-ladder`, unchanged from 2026-11-16, with thresholds frozen on the constant-rate runs.
- 450 target jobs per entry and schedule.

## Decision (frozen rule): **fail**

The rule: under each schedule, `kv-ladder` must beat the best fixed action, picked in hindsight, with a paired 95% interval above zero.

| Schedule | Best fixed action | Its correct within loose | `kv-ladder` | `kv-ladder` minus best | Passes |
|---|---|---|---|---|---|
| step | `(4,0)` | 0.751 | 0.749 | -0.002 [-0.044, +0.042] | no |
| square | `(4,0)` | 0.709 | 0.720 | +0.011 [-0.029, +0.053] | no |

Under both schedules the controller is statistically level with the best fixed action, which is the same result as at constant rates. It does not beat it.

## What else the run shows

1. **The best fixed action no longer changes within these schedules.**
   - `(4,0)` is level with the best entry in both phase types (per-phase table in `README.md`).
   - Step: 0.777 in light phases and 0.700 in contended phases.
   - Square: 0.754 and 0.662. In the square schedule's contended phases, `(1,0)` reaches 0.667.
   - In the constant-rate run of 2026-11-22, `(4,0)` fell to 0.520 at the contended rate.
   - Two differences between the runs, recorded here as confounds and not as a tested cause:
     - **Phase length.** Contended phases last 300 to 406 s here, against the whole 1,218 s window at constant rate. The KV backlog has less time to build. `(4,0)` preemptions per cell were 67 to 1,755 here, against 2,923 to 5,314 in the constant-rate contended cells.
     - **GPU power.** Cells here averaged about 134 to 142 W against a 175 W limit. Constant-rate contended cells averaged about 107 to 125 W where power was recorded. Control background p95 was similar: 22.5 to 24.7 s in the contended phases here, against 22.7 to 26.7 s in the constant-rate control cells.
2. **Depth fails in contended phases, and the controller avoids it.**
   - `(1,2048)` keeps its accuracy (0.748 to 0.780) but delivers only 0.393 to 0.401 within the loose target.
   - `kv-ladder` moved 137 of 222 (square) and 92 of 150 (step) contended-phase jobs to width.
   - It kept depth for 215 of 228 and 294 of 300 light-phase jobs.
   - `kv-ladder` minus `(1,2048)` in contended phases: +0.275 [+0.200, +0.347] (square) and +0.320 [+0.227, +0.418] (step).
3. **Per GPU-second the controller is cheaper than the action it ties.**
   - Correct within loose per GPU-second: `kv-ladder` 0.712 (step) and 0.723 (square), against `(4,0)` 0.494 and 0.512.
   - The gaps are +0.217 [+0.163, +0.270] and +0.212 [+0.158, +0.266].
   - `(1,0)` is still the cheapest entry: 1.575 and 1.717 per GPU-second, at a lower correct-within-loose rate (0.687).
   - This is a secondary metric and does not change the decision.
4. **`mix-kv-ladder` is worse than `kv-ladder`.**
   - Whole window: +0.069 [+0.027, +0.111] (step) and +0.067 [+0.024, +0.109] (square).
   - The gap comes from the contended phases: +0.213 and +0.144.
5. **Tight target.**
   - The thresholds were frozen for the loose target, and under the tight target the controller is poor.
   - Correct within tight: `kv-ladder` 0.322 (step) and 0.382 (square), against 0.638 and 0.618 for `(4,0)`.
6. **Machine state.**
   - No cell exceeded the 10% power check (largest deviation +4.1%).
   - Control background p95 ranged from 21.97 to 23.89 s, so no block met the 25% rerun rule and none was rerun.
   - Thermal throttling was reported in 0 to 99% of samples per cell. It is listed per cell in `summary.json`.
7. **Answer validity.** No transport failures. `(1,0)` returned no answer for 42 to 43 of 450 jobs; every other entry for 1 to 16. All are kept in the denominators.

## What this means for the project

- The current claim holds in its weaker form:
  - depth and width load the server differently;
  - depth collapses under contention;
  - a one-signal controller avoids the collapse without being told the load, and stays level with the best fixed action, now also under two time-varying schedules.
- The stronger claim, that adapting beats every fixed action when the load changes, is **not supported** on these schedules.
  - With 300 to 406 s contended phases, width alone stays good in both phase types, so a fixed `(4,0)` leaves nothing for the controller to gain.
- Next steps that follow from this run, each needing its own protocol written before data:
  - schedules with longer contended phases, or a higher contended rate, where `(4,0)` is known to collapse (the constant-rate result);
  - a cost-aware objective, since the controller's GPU-second saving against `(4,0)` is already measured;
  - the A6000 replication (#15), which is running with the frozen protocol.
