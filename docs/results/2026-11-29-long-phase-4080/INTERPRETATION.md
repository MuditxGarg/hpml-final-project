# Issue #11 follow-up: one long contended phase on the RTX 4080 laptop. Interpretation

Hand-written note on the generated `README.md` here. All numbers come from `summary.json` and `decision.json` in this directory, from the logged run `issue11b-long-phase-4080-20261128`:
- commit `5ffba14`;
- 3 blocks × 6 cells, status `complete`;
- seeds 20261211 to 20261213.

**This test was designed after #11 failed.** Its protocol (`protocol/PROTOCOL.md`) was posted on issue #11 before the first cell. #11 itself stays a fail ([its result](../2026-11-28-time-varying-4080/INTERPRETATION.md)).

## Setup

- Schedule `square` with 609 s phases: a 60 s light warm-up, 609 s at the light rate (1.231 req/s), then 609 s at the contended rate (2.463 req/s).
- Entries and policies are as in #11.

## Decision (same rule as #11): **fail**

| | Correct within loose |
|---|---|
| Best fixed action `(4,0)` | 0.736 [0.676, 0.798] |
| `kv-ladder` | 0.727 [0.667, 0.784] |
| `kv-ladder` minus `(4,0)` | -0.009 [-0.051, +0.033] |
| `(1,0)` | 0.711 |
| `(1,2048)` | 0.596 |
| `mix-kv-ladder` | 0.684 |

## The hypothesis was not confirmed

The protocol predicted that a sustained 609 s contended phase would bring back the collapse of width seen at a constant contended rate. It did not.

- **Contended half: `(4,0)` still at 0.729 correct within loose.**
  - It is level with `(1,0)` (0.707), with `(1,0)` minus `(4,0)` = -0.022 [-0.058, +0.013].
  - `(4,0)` had 29 to 385 preemptions per cell. In the constant-rate contended cells of 2026-11-22 it had 2,923 to 5,314.
- **Depth still collapses on latency, without preemption.**
  - In the contended half, `(1,2048)` keeps its accuracy (0.769) but only 0.462 of its answers arrive within the loose target.
  - Its cells had 0 preemptions. Its loss is queueing delay from long generations, not KV eviction.
  - `kv-ladder` avoided it: 143 of 225 contended-half jobs went to width. `kv-ladder` minus `(1,2048)` in the contended half: +0.231 [+0.170, +0.296].
- **Light half:** no entry is separated from `(1,0)` except `mix-kv-ladder` (+0.067 [+0.009, +0.122]).
  - `kv-ladder` chose depth for all 225 jobs and reached 0.760.
  - `(1,2048)` reached 0.729 and `(4,0)` 0.742.
- **`kv-ladder` was slightly behind `(4,0)` in the contended half (the interval touches zero).**
  - `(4,0)` minus `kv-ladder` there: +0.036 [0.000, +0.073].
  - Part of the controller's contended-half jobs still went to depth (39) or to `(1,0)` (43).

## Cost and other secondary results

- **Cost:** `kv-ladder` reaches the same correct on-time level as `(4,0)` at lower cost.
  - Correct within loose per GPU-second: 0.700 [0.585, 0.819] for `kv-ladder` against 0.514 [0.423, 0.624] for `(4,0)`. The gap is +0.185 [+0.136, +0.240].
  - `(1,0)` stays the cheapest at 1.776.
- **`kv-ladder` minus `mix-kv-ladder`:**
  - whole window: +0.042 [+0.004, +0.080];
  - contended half: +0.107 [+0.056, +0.160].
- **Tight target:** `kv-ladder` 0.373 against 0.638 for `(4,0)` and 0.673 for `(1,0)`. The thresholds were frozen for the loose target.
- **Machine state:**
  - no power flags (largest deviation +3.9%);
  - control background p95 21.19 to 22.78 s, so no block was rerun;
  - mean GPU power about 138 to 144 W per cell.
- **Answer validity:** no transport failures. `(1,0)` had 35 of 450 with no answer; other entries 0 to 12. All are kept in the denominators.

## What this changes

Across #11 and this follow-up, at this machine state (cells about 134 to 144 W), `(4,0)` does not collapse under the contended rate. That holds for 300 s, 406 s and 609 s phases. So the best fixed action is `(4,0)` throughout, and the controller ties it.

The constant-rate result of 2026-11-22, where `(4,0)` fell to 0.520 with thousands of preemptions, was measured at about 107 to 125 W. Two explanations remain open:
- the collapse needs contention sustained for longer than 609 s;
- the collapse depends on GPU power state. A faster GPU finishes sequences sooner and holds less KV at the same arrival rate.

**This is untested here.** A constant-rate contended rerun of `(1,0)` and `(4,0)` at the current power state separates the two. Only that rerun can say whether the 2026-11-22 flip of the best fixed action holds at the current machine state.
