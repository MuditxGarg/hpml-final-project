# Controllers v2 and v3 on the A100: interpretation

## Setup

- **Machine and model:** GCP A100 SXM4 40 GB (spot), Qwen3-1.7B, KV pinned to 55,664 tokens.
- **Rates:** the A100's own calibration of 2026-11-29: light 3.964 and contended 7.318 req/s.
- **Questions:** the 150-question cohort.
- **Seeds:** 20261701, 20261702 and 20261703. These are new; no threshold was fitted on them.
- **Policies:** frozen before the run, in `protocol/policies.json` (sha256 `28330696…`). The protocols in `protocol/` were posted on #30 before any data.

## Entries

- **`qkv-ladder` (v2):** the `kv-ladder` KV limits, applied only to the 98 questions whose out-of-fold probe gain estimate clears a threshold. That threshold was tuned on the 350 non-cohort questions.
- **`qkv-ladder-random`:** the same rules with 98 randomly flagged questions.
- **`kv-switch` (v3):**
  - It chooses `(1,2048)` while the 60 s mean KV usage is below 0.4838, and `(1,0)` otherwise. It never uses width.
  - 0.4838 is the midpoint of the calibration's light and contended rung KV means, so the limit comes from the calibration alone.
- **Baselines:** `kv-ladder` (frozen 2026-11-16) and `mix-kv-ladder`, beside control, `(1,0)`, `(4,0)` and `(1,2048)`.

## Results

Correct within the loose target, as a share of 450 jobs per entry, and background harm:

| entry | light | contended | contended per GPU-s | contended bg within tight | contended preemptions |
|---|---|---|---|---|---|
| `(1,0)` | 0.689 | **0.718** | 7.095 | 0.473 | 317 |
| `(4,0)` | **0.773** | 0.382 | 0.970 | 0.031 | 5,293 |
| `(1,2048)` | 0.753 | 0.067 | 0.276 | 0.021 | 5,201 |
| `kv-ladder` | 0.751 | 0.693 | 3.435 | 0.169 | 2,115 |
| `mix-kv-ladder` | 0.776 | 0.218 | 0.827 | 0.026 | 4,961 |
| `qkv-ladder` | 0.771 | 0.707 | 3.720 | 0.213 | 1,550 |
| `qkv-ladder-random` | 0.744 | 0.720 | 3.992 | 0.249 | 1,323 |
| `kv-switch` | **0.796** | 0.700 | 6.867 | 0.459 | 340 |

The preemption values are means per cell.

## `kv-switch`: passes S1, S2 and S3

- **S1, no loss against the best fixed action:**
  - light, minus `(4,0)`: +0.022 [−0.031, +0.076];
  - contended, minus `(1,0)`: −0.018 [−0.049, +0.013].
- **S2, less harm than `kv-ladder` under contention:** background within tight is higher in 3 of 3 contended blocks: 0.469 vs 0.225, 0.360 vs 0.052, 0.548 vs 0.229.
- **S3, cheaper than `kv-ladder` under contention:** +3.431 correct per GPU-second [+2.732, +4.221].
- **Beyond the rules:** at the light rate it beats `(1,2048)` by +0.042 [+0.016, +0.073] and `kv-ladder` by +0.044 [+0.009, +0.082].
- **The other adaptive entries:**
  - `kv-ladder` is within noise of the best fixed action at both rates. Under contention, though, it cuts background on-time share from 0.473 to 0.169 and triples preemptions over `(1,0)`.
  - `kv-switch` keeps the accuracy and nearly removes the harm.

## `qkv-ladder` (v2): fails

- **P1 holds:**
  - light, minus `(4,0)`: −0.002 [−0.047, +0.040];
  - contended, minus `(1,0)`: −0.011 [−0.040, +0.018].
- **P2 fails under contention:** minus `kv-ladder` per GPU-second is +0.285 [−0.104, +0.767]. It holds at light: +0.549 [+0.354, +0.773].
- **P3 fails:** at light, minus `qkv-ladder-random` is +0.027 [−0.016, +0.067].
  - Its cost saving comes from answering about a third of the questions fast, not from choosing which ones.
  - This agrees with the routing headroom analysis (#29), and the v2 close-out is tracked in #46.

## Machine state

- **Power check:** 1 of 48 cells is flagged. Seed 20261701 contended `(4,0)` drew +10.4% over its block control. It affects only comparisons involving that cell, and is reported, not dropped.
- **Control p95:** no block exceeded 1.25 × the median.

## What this does and does not show

- Under a constant rate a load-adaptive policy can at best equal the best fixed action at that rate, and `kv-switch` does, at both rates, without being told the rate.
- In the five-seed light-to-contended test, the switch delivered 535/750 timely correct answers and the best fixed action delivered 533/750. The paired 95% interval for the difference ranges from −3.20 to +3.47 percentage points. [Time-varying A100 result](../2026-12-02-a100-switching-load/README.md)
- **Single model and dataset.** The A6000 and 4080 seeds of the same protocol are reported separately; machines are never pooled.
