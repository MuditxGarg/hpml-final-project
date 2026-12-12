# Cross-GPU comparison: RTX 4080 Laptop, RTX A6000, A100 and L4. Interpretation

Hand-written note on the generated `README.md` (built by `cross_gpu.py`). Every number below comes from the scored runs listed there, or from the per-cell fields of their `summary.json`. The protocol and its one deviation are in `protocol/`; both were written before any 4080, A100 or L4 data of this study. GPUs are never pooled: each GPU is compared only with itself, at its own calibrated rates and latency targets.

## Setup

- **Same server on every GPU:**
  - Qwen3-1.7B BF16, vLLM 0.32.0, code commit `a49412d`;
  - KV cache pinned to **55,664 tokens**, so the KV-fraction thresholds of the controller (frozen on the 4080 on 2026-11-16) mean the same on every GPU.
- **Entries:**
  - control, `(1,0)`, `(4,0)`, `(1,2048)`;
  - `kv-ladder` and the load-blind `mix-kv-ladder`, unchanged.
- **Cohort:** the 150-question proportional cohort and its gold answers. Seeds start at 20261301 on every GPU.

| GPU | Where | Idle p95 (s) | Light (req/s) | Contended (req/s) | Blocks scored | Jobs per entry and rate | Mean GPU power (W) |
|---|---|---|---|---|---|---|---|
| RTX 4080 Laptop | local, 2026-11-29 state | 10.70 | 1.260 | 2.521 | 2 (1 seed) | 150 | 132 to 150 |
| RTX A6000 | Insomnia | 6.84 | 1.965 | 3.650 | 10 (5 seeds) | 750 | 298 to 299 |
| A100 SXM4 40GB | GCP spot | 4.79 | 3.964 | 7.318 | 4 (2 seeds) | 300 | 246 to 335 |
| L4 | GCP spot | 16.08 | 0.921 | 1.710 | 3 | 150 light, 300 contended | 70 to 72 |

- **Rate selection:** the rate rule chose every rate.
  - On the A100 the standard ladder found no contention: every rung was stable and the top one reached only 1.50 × idle p95. As written in `protocol/DEVIATIONS.md`, the calibration was repeated with the same rule, seed and anchor, and with a longer fraction list. The unfinished first attempt is kept as `a100-calibration.unfinished-20261129T214535`.
- **Incomplete runs:**
  - The L4 run reached its deadline before block `seed-20261302-light`, so its light rate has one seed.
  - The 4080 run has one seed, as the protocol allowed, so its intervals are the widest.
- **Machine state:**
  - No cell on any GPU failed the 10% power check against its block control.
  - No block was rerun.
  - The L4 sat at its 72 W cap throughout.

## Question 1: does the best fixed action flip with load?

Correct within the loose target of each GPU; paired 95% intervals.

| GPU | Light: `(1,0)` minus `(4,0)` | Light: `(1,0)` minus `(1,2048)` | Contended: `(1,0)` minus `(4,0)` | Contended: `(1,0)` minus `(1,2048)` |
|---|---|---|---|---|
| RTX 4080 Laptop | -0.080 [-0.133, -0.033] | -0.080 [-0.153, -0.007] | -0.013 [-0.073, +0.047] | **+0.387 [+0.293, +0.473]** |
| RTX A6000 | -0.043 [-0.069, -0.015] | -0.068 [-0.116, -0.021] | +0.000 [-0.025, +0.027] | **+0.300 [+0.244, +0.356]** |
| A100 40GB | -0.073 [-0.120, -0.030] | -0.077 [-0.140, -0.013] | **+0.273 [+0.217, +0.330]** | **+0.617 [+0.547, +0.680]** |
| L4 | -0.013 [-0.067, +0.033] | -0.053 [-0.127, +0.013] | **+0.260 [+0.200, +0.317]** | **+0.633 [+0.567, +0.700]** |

- **Depth collapses under contention on all four GPUs.**
  - `(1,2048)` keeps its accuracy (0.764 to 0.787 at the contended rate), but only 0.063 to 0.395 of its answers arrive within the loose target.
- **Width collapses on the A100 and the L4, not on the A6000 or the 4080 at its 2026-11-29 state.**
  - On the A100 and the L4, `(4,0)` falls to 0.407 and 0.437 on time, against accuracies of 0.740 and 0.750.
  - The 4080 did show a width collapse at its 2026-11-22 state (`2026-11-29-same-seed-contended-4080`), so on that machine it depends on machine state as well.
- **Extra compute pays off at the light rate:**
  - on the 4080, A6000 and A100, both intervals exclude zero, so the full four-interval flip holds on the **A100**;
  - on the **L4** the light-rate intervals include zero (one seed at that rate), so the flip is not established there, although both contended intervals exclude zero.

## Question 2: does the frozen controller transfer?

`kv-ladder` minus every tied best fixed action, correct within loose:

| GPU | Light | Contended |
|---|---|---|
| RTX 4080 Laptop | `(4,0)` -0.007 [-0.080, +0.067]; `(1,2048)` -0.007 [-0.047, +0.033] | `(4,0)` -0.013 [-0.073, +0.047] |
| RTX A6000 | `(1,2048)` +0.008 [-0.013, +0.031] | `(1,0)` -0.011 [-0.035, +0.016]; `(4,0)` -0.011 [-0.037, +0.016] |
| A100 40GB | `(1,2048)` +0.010 [-0.030, +0.050] | `(1,0)` +0.017 [-0.020, +0.057] |
| L4 | `(1,2048)` -0.027 [-0.087, +0.027] | `(1,0)` -0.030 [-0.070, +0.013] |

- **The controller tracks the best fixed action at all eight GPU and rate pairs.** It beats it at none.
- **It is the only entry never significantly below the best fixed action in any of the eight pairs:**
  - `(1,0)` is below at the light rate on the 4080, A6000 and A100;
  - `(1,2048)` is below under contention everywhere;
  - `(4,0)` is below under contention on the A100 and L4;
  - `mix-kv-ladder` is below under contention everywhere: `kv-ladder` minus it is +0.133, +0.167, +0.497 and +0.390.
- **The same thresholds work unchanged on GPUs whose contended rates differ by a factor of 4.3** (1.710 to 7.318 req/s). That is expected if the controller reads a quantity that means the same thing on each GPU: the KV fraction of an identically sized cache.

## Question 3: cost (correct within loose per GPU-second)

| GPU | Light `(1,0)` | Light `kv-ladder` | Contended `(1,0)` | Contended `kv-ladder` |
|---|---|---|---|---|
| RTX 4080 Laptop | 1.265 | 0.625 | 2.350 | 0.779 |
| RTX A6000 | 1.913 | 0.979 | 3.419 | 1.119 |
| A100 40GB | 3.747 | 1.771 | 6.810 | 3.598 |
| L4 | 0.974 | 0.446 | 1.617 | 0.673 |

`(1,0)` is the cheapest per GPU-second on every GPU at both rates. The controller buys its light-rate accuracy at about half the per-GPU-second value of `(1,0)`.

## Question 4: mechanism (descriptive)

Per-cell fields from each `summary.json` at the contended rate (range over blocks):

| GPU | Control: KV max | Control: preemptions | `(4,0)`: preemptions | `(4,0)`: background p95 (s) | `(1,2048)`: preemptions |
|---|---|---|---|---|---|
| RTX 4080 Laptop | 0.92 | 0 | 1,275 | 40.5 | 1,152 |
| RTX A6000 | 0.95 | 0 | 366 to 3,277 | 19.7 to 34.8 | 52 to 1,091 |
| A100 40GB | 1.00 | 126 to 247 | 4,531 to 5,093 | 27.4 to 44.3 | 4,565 to 5,679 |
| L4 | 1.00 | 8 to 36 | 3,983 to 4,224 | 95.9 to 156.4 | 4,285 to 4,389 |

- **Where width collapsed (A100, L4), the background load alone already filled the KV cache:**
  - the control cell reached KV maximum 1.0 and had preemptions with no target jobs at all;
  - adding `(4,0)` then drove preemptions to about 4,000 to 5,000 per cell.
- **Where width survived (A6000, 4080 at this state)**, the control cell stayed below a full cache and had no preemptions.
- **This is a hypothesis, not a tested cause.** Four GPUs give two points on each side, and the calibration rule places the contended rate at a different depth of saturation on each GPU. It suggests a testable next step: run width at controlled control-KV levels on one GPU.
- **Not done yet:** the KV fluid model fit (protocol item 4) is not part of this note.

## Tight target and answer validity

- **Tight target:** depth is almost never on time at the contended rate. `(1,2048)` reached 0.017 to 0.067 on all four GPUs.
- **Answer validity:**
  - `(1,0)` returned no answer for 6 to 9% of jobs on every GPU. Examples: 11 of 150 at the 4080's light rate, 65 of 750 at the A6000's light rate.
  - The L4 had 2 timeouts for `(1,2048)` under contention.
  - Every such job is kept in the denominators.

## What this establishes

1. **Depth's cost under load is latency, on every GPU tested.** This is a robust cross-hardware result.
2. **Whether width survives contention depends on the GPU and its state.**
   - It collapses where the contended background already saturates the pinned KV cache.
   - So no single fixed action is best across GPUs and loads.
3. **A one-signal controller frozen on a laptop GPU tracks the best fixed action on three other GPUs without retuning.** It never beats that action, and it is never significantly below it.
4. **`(1,0)` remains the most efficient per GPU-second everywhere.** At the light rate the best fixed action is 5 to 8 points above `(1,0)` (significant on the 4080, A6000 and A100), and it costs about half the per-GPU-second value.
