# RTX A6000 (Insomnia) calibration and constant-rate replication. Interpretation

Hand-written note on the generated `README.md`. All numbers come from the files in this directory, which hold three logged runs:
- the calibration `sustained-calibration-a6000-20261128-seed1042`;
- runs A (seeds 20261301 to 20261303) and B (seeds 20261304 and 20261305), assembled into `matched-a6000-150q-assembled-20261129`. That gives 10 blocks of 9 cells and 750 target jobs per entry and rate.

The protocol (`protocol/PROTOCOL.md`) was frozen before any A6000 data. Results are never pooled with the RTX 4080 laptop.

## Setup

- **Hardware:** one RTX A6000 per Slurm job on nodes ins092 and ins093. Sessions recorded GPU UUIDs and node names.
- **Software:** vLLM 0.32.0 and torch 2.13.0 built for CUDA 12.9, from the pinned lock. Code commit `a49412d`.
- **KV cache pinned to the laptop size, 55,664 tokens.** The frozen 4080 thresholds therefore mean the same KV fractions here.
- **Calibration (same settings and seed as the 4080):**
  - idle p95 6.84 s, so the targets are 13.68 s (tight) and 27.37 s (loose);
  - light rate 1.965 req/s (rung 2); contended rate 3.650 req/s, the top rung;
  - every rung was stable.
- **Entries:**
  - control, `(1,0)`, `(4,0)` and `(1,2048)`;
  - frozen on the 4080 and unchanged: `kv-ladder`, `mix-kv-ladder`, `queue-ladder`, and the ablations `kv-depth-only` and `kv-width-only`.
- **Machine state:**
  - mean GPU power 298 to 299 W in every cell, against a 300 W cap;
  - no power flags;
  - control background p95 9.92 to 10.39 s (light) and 14.36 to 16.29 s (contended), so no block was rerun;
  - no transport failures in any entry.

## Question 1: does the best fixed action flip with load? **Half of it does.**

Correct within the loose target:

| Rate | `(1,0)` | `(4,0)` | `(1,2048)` |
|---|---|---|---|
| light | 0.701 | 0.744 | 0.769 |
| contended | 0.695 | 0.695 | 0.395 |

- **Light:** `(1,0)` minus `(1,2048)` = -0.068 [-0.116, -0.021] and `(1,0)` minus `(4,0)` = -0.043 [-0.069, -0.015]. Extra compute pays off.
- **Contended, depth collapses:** `(1,0)` minus `(1,2048)` = +0.300 [+0.244, +0.356].
  - `(1,2048)` keeps its accuracy (0.764), but only 0.395 of answers arrive within the loose target.
  - It had 52 to 1,091 preemptions per cell.
- **Contended, width does not collapse:** `(1,0)` minus `(4,0)` = 0.000 [-0.025, +0.027].
  - `(4,0)` filled the cache (KV maximum 1.0) and had 366 to 3,277 preemptions per cell, but kept its on-time answers.

By the four-interval rule the full flip is **not replicated**. The pattern matches the 4080 at its current machine state (2026-11-29): depth collapses under contention, width does not.

## Question 2: does the frozen controller track the best fixed action? **Yes, at both rates.**

- **Light:** best fixed `(1,2048)` 0.769, `kv-ladder` 0.777.
  - `kv-ladder` minus `(1,2048)` = +0.008 [-0.013, +0.031], so it tracks.
  - It chose depth for 745 of 750 jobs.
- **Contended:** `(1,0)` and `(4,0)` tie at 0.695, `kv-ladder` 0.684.
  - Against `(1,0)`: -0.011 [-0.035, +0.016]. Against `(4,0)`: -0.011 [-0.037, +0.016]. It tracks.
  - It chose width for 495 jobs, `(1,0)` for 144 and depth for 111.
  - Against `(1,2048)`: +0.289 [+0.243, +0.340].
- **No retuning:** thresholds frozen on the 4080 on 2026-11-16 transferred to a different GPU unchanged. That works because the cache was pinned to the same size.
- **Against the load-blind mixture:** +0.023 [-0.011, +0.056] (light) and +0.167 [+0.128, +0.204] (contended).

## Question 3: baselines and ablations (secondary)

`kv-ladder` minus each, correct within loose:

| Rate | `queue-ladder` | `kv-depth-only` | `kv-width-only` |
|---|---|---|---|
| light | +0.017 [-0.029, +0.064] | +0.009 [-0.013, +0.032] | +0.031 [-0.017, +0.079] |
| contended | -0.020 [-0.047, +0.005] | +0.015 [-0.012, +0.041] | -0.024 [-0.048, 0.000] |

- No interval excludes zero.
- On this GPU, at these rates, the KV signal is not measurably better than the queue signal, and neither rung alone is measurably worse than the full ladder.
- `kv-width-only` (width when KV is below 0.8, otherwise `(1,0)`) is level with the best entry at both rates. Width was never harmful here.

## Cost (correct within loose per GPU-second)

| Rate | `(1,0)` | `(4,0)` | `(1,2048)` | `kv-ladder` |
|---|---|---|---|---|
| light | 1.913 | 0.600 | 0.970 | 0.979 |
| contended | 3.419 | 0.936 | 0.867 | 1.119 |

`(1,0)` is by far the cheapest per GPU-second at both rates, as on the 4080.

## Tight target and answer validity

- **Tight target (13.68 s):** depth is almost never on time. `(1,2048)` reached 0.221 (light) and 0.067 (contended), and `kv-ladder` 0.223 and 0.517.
- **Answer validity:** `(1,0)` returned no answer for 65 and 67 of 750 jobs (light and contended). The other entries returned none for 0 to 59. All are kept in the denominators.

## What this means for the cross-GPU study

- On both the A6000 and the 4080 at its current state:
  - depth's cost under load is latency, so it loses on-time answers when the server is contended;
  - width survives contention at these rates.
- The controller frozen on one GPU tracks the best fixed action on another GPU without retuning.
- The A6000 reaches its contended rate (3.65 req/s) at about 1.5 times the 4080's (2.52 req/s at the current state).
