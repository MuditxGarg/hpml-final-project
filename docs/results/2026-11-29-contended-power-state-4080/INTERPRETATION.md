# Constant contended rate at the current GPU power state (RTX 4080 laptop). Interpretation

**Update 2026-11-29:** the same-seed rerun and the recalibration ([note](../2026-11-29-same-seed-contended-4080/INTERPRETATION.md)) confirm that the difference from 2026-11-22 is the machine state, not the seeds. They also show that background-only capacity barely changed. The mechanism sentence below (sequences finish sooner and hold less cache) is a hypothesis, not a measurement.

Hand-written note on the generated `README.md`. All values come from `summary.json` here, from the logged run `contended-power-state-4080-20261129`:
- commit `5ffba14`, the same server and KV cache (55,664 tokens) as #11;
- seeds 20261221 to 20261223;
- constant contended rate 2.463 req/s;
- 3 blocks × 4 cells.

The protocol (`protocol/PROTOCOL.md`) was posted on issue #8 before the first cell.

## Question 1: does the contended-rate pattern of 2026-11-22 hold? **No.**

| Entry | Correct within loose | Accuracy | Correct within loose per GPU-s | Mean GPU power (W) |
|---|---|---|---|---|
| `(1,0)` | 0.700 [0.642, 0.760] | 0.700 | 2.410 | 145.8 |
| `(4,0)` | 0.720 [0.656, 0.784] | 0.764 | 0.673 | 149.6 |
| `(1,2048)` | 0.389 [0.324, 0.456] | 0.771 | 0.583 | 146.6 |

- `(1,0)` minus `(4,0)`: -0.020 [-0.053, +0.016]. **Not above zero.**
- `(1,0)` minus `(1,2048)`: +0.311 [+0.253, +0.373]. Above zero.

The rule needed both intervals above zero, so the pattern does not hold at this power state. **Depth still collapses under contention. Width does not.**

## Question 2: mechanism (descriptive)

- **`(4,0)`:**
  - 15, 486 and 497 preemptions per cell;
  - KV maximum 0.98 to 1.0;
  - waiting maximum 0 to 38.
- **`(1,2048)`:** 0 to 119 preemptions. Its loss is latency, not preemption: accuracy 0.771, but 0.389 within the loose target.
- **Throttling:** thermal throttling was recorded in at most 1% of samples per cell, and power-cap throttling in at most 1%.
- **Power and latency:** cells averaged 144.6 to 150.2 W. Control background p95 was 21.48 to 23.04 s.
- **No power flags; no reruns.**

## Question 3: side by side with 2026-11-22 (different machine state; not differenced)

| | 2026-11-22 contended cells | This run |
|---|---|---|
| Mean GPU power per cell | about 112 to 125 W (fixed cells) | 144.6 to 150.2 W |
| `(4,0)` correct within loose | 0.520 | 0.720 |
| `(4,0)` preemptions per cell | 2,923 to 5,314 | 15 to 497 |
| `(1,0)` correct within loose | 0.684 | 0.700 |
| Control background p95 | 22.7 to 26.7 s | 21.48 to 23.04 s |

- The 2026-11-22 run recorded neither the power limit nor the throttle reasons. Its lower power can't be split into a lower limit and thermal throttling. The laptop's default limit had been 115 W, and cells here report a 175 W limit.
- Control latency is similar in both runs, so the background load alone does not separate them. **What differs is how the extra sequences of `(4,0)` interact with the KV cache.** At the higher power, sequences finish sooner and hold less cache, and preemption stays rare.

## What this changes

1. **The flip of the best fixed action depends on the machine state.**
   - The "`(1,0)` beats width under contention" half of the 2026-11-22 result held at about 112 to 125 W.
   - It does not hold at about 145 to 150 W.
   - The "depth collapses under contention" half holds at both.
   - Reports must state the power state next to the flip result and must not present the width collapse as a property of the rate alone.
2. **It explains #11 and its follow-up.**
   - Under the time-varying schedules, `(4,0)` did not collapse because at this power state it does not collapse even at a constant contended rate.
   - Phase length was not the reason.
3. **The controller result is consistent.**
   - `kv-ladder` tracked the best fixed action in every run so far. It tracked `(1,0)` or `(4,0)` at 2026-11-22 power, and `(4,0)` at the current power.
   - It did so with fixed thresholds and without being told the rate or the power state.
   - Beating the best fixed action needs a regime where that action changes within the window, for example a heavier contended rate at this power state.
4. **The power limit is now a controlled variable.** Runs whose results are compared must record the power limit, throttle reasons and mean power. Issue #8 tracks this.
