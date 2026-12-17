# Controller Comparison

One place for every controller result in this repo. No new runs: all numbers are copied from the linked reports. GPUs are never pooled; each row compares entries run on the same GPU, trace and seeds.

## Bottom line

- Across the reported constant- and changing-load studies, every primary paired 95% interval against the best fixed action includes zero or favours the fixed action. Several controller point estimates are higher.
- **`kv-ladder` (v1) is the only entry never significantly below the best fixed action** in all 8 GPU × rate pairs, with thresholds frozen on the 4080 and never retuned.
- **`(1,0)` is the cheapest per GPU-second everywhere.** Whenever efficiency is the primary metric, `(1,0)` wins.
- **`kv-switch` (v3) improves background safety under constant load, but not universally.** On the contended A100 constant-rate run, it brought background delivery close to the level of `(1,0)` while keeping timely target accuracy within the uncertainty of the best fixed action. However, in the A100 changing-load run, it harmed background traffic more than `(1,0)` in 5 of 5 blocks.
- **Why:** under changing load one fixed action (`(4,0)` or `(1,0)`) already handles both phases. Headroom is small but not always zero: per-phase hindsight beats the best fixed action by at most 0.004 (0.4 percentage points) on the A6000 switching-load run and by 0.020 [+0.005, +0.036] (2.0 percentage points) on the A100 light-first workload, where `kv-switch` captured almost none of it. [A100 reconstruction](../2026-12-02-a100-switching-load/README.md)

## Controllers

| Name | Signal | Rule | Actions | Status |
|---|---|---|---|---|
| `kv-ladder` (v1) | Instant KV usage at arrival | < 0.5 → `(1,2048)`; < 0.8 → `(4,0)`; else `(1,0)` | 3 | Frozen 2026-11-16 on the 4080 |
| `mix-kv-ladder` | None (hash) | Load-blind mixture of v1's actions | 3 | Baseline |
| `qkv-ladder` (v2) | KV + probe score | v1 limits, only for questions the probe flags | 3 | Dropped: no better than random flagging |
| `kv-switch` (v3) | 60 s mean KV usage | < per-GPU midpoint → `(1,2048)`; else `(1,0)` | 2 | Midpoint from calibration only (A100 0.4838, A6000 0.3617, 4080 0.3721) |
| Two-action controller | Instant KV usage | v1 without the width rule | 2 | A6000 width ablation |
| Queue-aware shortening | Queue state | Shorten 1/3 of targets 2,048 → 1,536 tokens | 2 | L40S; analysed in PR #61 |

Actions are `(N, B)`: N samples, B thinking tokens. `(1,0)` = cheap, `(4,0)` = width, `(1,2048)` = depth.

## Metrics

- **Correct within loose:** share of target questions answered correctly within the loose latency target. Primary in the 4080, cross-GPU, A100 and early A6000 studies.
- **Per attributed GPU-second:** correct on-time answers per GPU-second attributed to targets by generated-token share. Primary in the later A6000 studies (2026-12-02).
- Intervals are paired 95% bootstrap intervals over questions.

## 1. Constant load

Controller minus the best fixed action at that rate, correct within loose.

| Study | GPU | Controller | Light | Contended | Result |
|---|---|---|---|---|---|
| [3 seeds, 150 q](../2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md) | 4080 | `kv-ladder` | −0.011 [−0.042, +0.020] vs `(1,2048)` | +0.009 [−0.027, +0.042] vs `(1,0)` | Tie |
| [5 seeds](../2026-11-29-a6000-replication/INTERPRETATION.md) | A6000 | `kv-ladder` | +0.008 [−0.013, +0.031] vs `(1,2048)` | −0.011 [−0.035, +0.016] vs `(1,0)` | Tie, no retuning |
| [Cross-GPU](../2026-11-30-cross-gpu/INTERPRETATION.md) | 4080 (1 seed) | `kv-ladder` | −0.007 [−0.047, +0.033] vs `(1,2048)` | −0.013 [−0.073, +0.047] vs `(4,0)` | Tie |
| Cross-GPU | A100 | `kv-ladder` | +0.010 [−0.030, +0.050] vs `(1,2048)` | +0.017 [−0.020, +0.057] vs `(1,0)` | Tie |
| Cross-GPU | L4 | `kv-ladder` | −0.027 [−0.087, +0.027] vs `(1,2048)` | −0.030 [−0.070, +0.013] vs `(1,0)` | Tie |
| [v2/v3, 3 fresh seeds](../2026-12-02-controller-v3-a100/INTERPRETATION.md) | A100 | `kv-switch` | +0.022 [−0.031, +0.076] vs `(4,0)` | −0.018 [−0.049, +0.013] vs `(1,0)` | Tie |
| v2/v3 | A100 | `qkv-ladder` | −0.002 [−0.047, +0.040] vs `(4,0)` | −0.011 [−0.040, +0.018] vs `(1,0)` | Tie; vs random flagging +0.027 [−0.016, +0.067] |

- Against the load-blind mixture under contention, `kv-ladder` is ahead on every GPU: +0.133 (4080), +0.167 (A6000), +0.497 (A100), +0.390 (L4). Reading load does help; it just does not beat the best single action.
- Under each constant offered rate, the frozen switch's interval against the best fixed action included zero. The following runs change the rate within a cell.

## 2. Changing load

| Study | GPU | Schedule | Controller | Compared with | Difference | Result |
|---|---|---|---|---|---|---|
| [Issue #11](../2026-11-28-time-varying-4080/INTERPRETATION.md) | 4080 | step (406 s phases) | `kv-ladder` | `(4,0)` | −0.002 [−0.044, +0.042] | Tie (fail) |
| Issue #11 | 4080 | square (300 s) | `kv-ladder` | `(4,0)` | +0.011 [−0.029, +0.053] | Tie (fail) |
| [Long phase](../2026-11-29-long-phase-4080/INTERPRETATION.md) | 4080 | 609 s light → 609 s contended | `kv-ladder` | `(4,0)` | −0.009 [−0.051, +0.033] | Tie (fail) |
| [Switching load](../2026-11-30-varying-load-a6000/INTERPRETATION.md) | A6000 | `cl` (300 s) | `kv-ladder` | `(4,0)` | −0.009 [−0.051, +0.033] | Tie |
| Switching load | A6000 | `lc` (300 s) | `kv-ladder` | `(4,0)` | −0.011 [−0.056, +0.033] | Tie |
| [Five-seed A100 replay](../2026-12-02-a100-switching-load/README.md) | A100 | light → contended (205 s per phase) | `kv-switch` | `(1,0)` | +0.003 [−0.032, +0.035] | Interval includes zero |
| Same replay | A100 | light → contended | `kv-ladder` | `(1,0)` | +0.005 [−0.027, +0.036] | Interval includes zero |
| [Pilot, 50 q, 1 seed](../2026-12-02-dynamic-load-pilot-a6000/README.md) | A6000 | light–contended–light | `kv-ladder` | `(1,0)`, per GPU-s | −0.732 [−1.352, −0.281] | Loses on efficiency (+0.14 correct within loose) |
| [Width ablation, 75 q, 1 seed](../2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md) | A6000 | changing | Two-action | `(1,0)`, per GPU-s | −1.332 [−2.012, −0.804] | Loses |
| [Absolute ladder, 3 seeds](../2026-12-02-controller-absolute-ladder-a6000/INTERPRETATION.md) | A6000 | changing (2.5 / 4.5 req/s) | Two-action | `(1,0)`, per GPU-s | −1.223 [−1.896, −0.723]; 1.993 vs 3.216 | Loses |

**Headroom for any switcher** (A6000 switching-load run): per-phase hindsight minus the best fixed action = 0 (`cl`) and +0.004 [−0.036, +0.044] (`lc`).

**What removing width did** (A6000):

| Comparison | Ablation (1 seed) | Absolute ladder (3 seeds) |
|---|---|---|
| Two-action minus original, per GPU-s | +0.540 [+0.249, +0.841] | +0.712 [+0.488, +0.945] |
| Preemptions, original → two-action | 48 → 0 | 1,822 → 896 |
| Two-action minus its load-blind mixture, per GPU-s | +0.131 [−0.218, +0.492] | +0.686 [+0.415, +0.983] |

kv-switch (v3) under changing load (A100, 205 s square phases, seeds 20261801-05, 750 jobs per entry): kv-switch 0.713, (1,0) 0.711, a difference of +0.003 [−0.032, +0.035], so it fails the test. Per-phase hindsight reaches 0.731, +0.020 [+0.005, +0.036] over (1,0). Numbers are from issue 44.

During light load, v3 gained 16 timely correct answers against (1,0) and lost 14 during contention. Although the controller can react with up to about 60 s of lag (controller doc), its reconstructed trailing KV mean first reached the depth cutoff 8–22 seconds after the rate rose. Phase counts and telemetry

## 3. Cost: correct within loose per GPU-second

| Study | GPU | Rate / schedule | `(1,0)` | `kv-ladder` | Other |
|---|---|---|---|---|---|
| Cross-GPU | 4080 | light / contended | 1.265 / 2.350 | 0.625 / 0.779 | |
| Cross-GPU | A6000 | light / contended | 1.913 / 3.419 | 0.979 / 1.119 | |
| Cross-GPU | A100 | light / contended | 3.747 / 6.810 | 1.771 / 3.598 | |
| Five-seed A100 replay | A100 | light → contended | 5.280 | 2.427 | `kv-switch` 3.182 |
| Cross-GPU | L4 | light / contended | 0.974 / 1.617 | 0.446 / 0.673 | |
| v2/v3 | A100 | contended | 7.095 | 3.435 | `kv-switch` 6.867; `qkv-ladder` 3.720 |
| Issue #11 | 4080 | step / square | 1.575 / 1.717 | 0.712 / 0.723 | `(4,0)` 0.494 / 0.512 |

- `kv-ladder` costs about half of `(1,0)`'s per-GPU-second value at light load.
- Under changing load on the 4080 it ties `(4,0)` on accuracy at about 30% lower cost.

## 4. Harm to background traffic (A100, contended)

| Entry | Correct within loose | Background within tight target | Preemptions per cell |
|---|---|---|---|
| `(1,0)` | 0.718 | 0.473 | 317 |
| `kv-switch` | 0.700 | 0.459 | 340 |
| `qkv-ladder` | 0.707 | 0.213 | 1,550 |
| `kv-ladder` | 0.693 | 0.169 | 2,115 |
| `(4,0)` | 0.382 | 0.031 | 5,293 |

`kv-switch` passed all three v3 rules: no loss against the best fixed action, less harm than `kv-ladder` in 3/3 contended blocks, and +3.431 [+2.732, +4.221] more correct per GPU-second than `kv-ladder`.

## 5. Queue-aware output shortening (L40S)

From the [capacity follow-up](../2026-12-03-capacity-followup/README.md) and PR #61 (open, `docs/results/2026-12-08-controller-work-quality`):

| Quantity | 10% target share | 20% target share |
|---|---|---|
| Queue-aware minus random shortening, goodput | −2.56% | −2.78% |
| Server output cut by queue-aware (live) | 0.340% | 0.470% |
| Best possible cut, hindsight at the same quota | 0.658% | 1.267% |
| Long responses the queue rule picked | 24 / 70 | 41 / 141 |

The shortening action touches about 1% of server output, so selecting better cannot gain much.

## Why no controller wins

1. **Depth collapses under contention on every GPU** (only 0.063–0.395 of `(1,2048)` answers arrive on time). Every controller avoids it, which is why they tie the best action.
2. **Width collapses only where the background alone fills the KV cache** (A100, L4, and the 4080 at 40,000 KV tokens). Elsewhere `(4,0)` holds in both phases, so a single fixed action is already optimal.
3. **`(1,0)` is never far behind on accuracy and is 2–3× cheaper.** On efficiency, every extra-compute action loses.

## Caveats

- One model (Qwen3-1.7B), MATH-500 cohorts, synthetic background traffic.
- KV cache pinned to 55,664 tokens in every controller study except the L40S work.
- Several A6000 changing-load results use 1 seed (pilot, width ablation).
- The primary metric differs between studies (correct within loose vs per attributed GPU-second); compare within a row only.
- Attributed GPU-seconds split wall time by generated tokens; they are not measured compute.
