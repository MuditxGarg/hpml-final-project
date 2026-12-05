# KV-cache saturation test, Arm A: interpretation

**Question (#28).** Across four GPUs, width `(4,0)` collapsed under contention only where the contended background alone filled the KV cache (cross-GPU study, 2026-11-30). That was a correlation across machines. This test changes one variable on one machine.

**Design.**
- **Held fixed:** RTX 4080 Laptop, Qwen3-1.7B, code commit `bb73af5`, the 2026-11-29 contended rate (2.521 req/s), and seed 20261501. With the same seed, all three sizes replay the same background trace and target schedule.
- **Varied:** the KV cache was pinned to 55,664, 40,000 and 28,000 tokens.
  - The server was restarted for each size, and its log line was checked.
  - The protocol was frozen before the first cell (`protocol/PROTOCOL-armA.md`, posted on #28).

## Result

Correct within the loose target, out of 150 target jobs:

| KV tokens | control KV max | control preemptions | control bg p95 (s) | `(1,0)` | `(4,0)` | `(1,2048)` | `kv-ladder` |
|---|---|---|---|---|---|---|---|
| 55,664 | 0.86 | 0 | 23.1 | 100 | 107 | 25 | 107 |
| 40,000 | 1.00 | 2,266 | 38.1 | 101 | 17 | 2 | 95 |
| 28,000 | 1.00 | 11,128 | 174.1 | 12 | 6 | 3 | 9 |

Paired differences in the share correct within loose, with 95% bootstrap intervals over questions:

| KV tokens | `(1,0)` − `(4,0)` | `(1,0)` − `(1,2048)` | `(1,0)` − `kv-ladder` |
|---|---|---|---|
| 55,664 | −0.047 [−0.113, +0.020] | +0.500 [+0.413, +0.580] | −0.047 [−0.113, +0.013] |
| 40,000 | **+0.560 [+0.480, +0.640]** | +0.660 [+0.587, +0.740] | +0.040 [−0.020, +0.100] |
| 28,000 | +0.040 [+0.000, +0.080] | +0.060 [+0.027, +0.100] | +0.020 [+0.000, +0.047] |

## Against the pre-stated predictions

- **P1 holds.**
  - At 55,664 tokens the control does not saturate (KV max 0.86, no preemptions), and width does not collapse.
  - At 40,000 tokens, the largest tested size whose control saturates, width loses 90 correct answers (107 → 17). The interval lies far above zero.
  - Machine, model, code, rate and request trace are the same, so the collapse of width is caused by the background filling the KV cache, not by the GPU type.
- **P3 holds.** Depth `(1,2048)` collapses at every size, with or without saturation. Depth's loss under contention is a latency effect: long generations miss the target. It needs no memory saturation.
- **P4 holds, narrowly at 28,000.** `kv-ladder` is never significantly below the best fixed action. At 28,000 tokens the `(1,0)` − `kv-ladder` interval is [+0.000, +0.047]: its lower end touches zero, so it does not exclude zero.
- **28,000 tokens is overload, not just saturation.**
  - The background alone misses the tight target for 99% of requests (control within tight 0.011), with a p95 of 174 s.
  - Every entry fails there, so this size shows the end of the curve rather than a choice between actions.

## Harm to the background (pre-stated secondary metric)

At 40,000 tokens the background share within the tight target is:

| control | `(1,0)` | `kv-ladder` | `(4,0)` |
|---|---|---|---|
| 0.397 | 0.037 | 0.020 | 0.012 |

The harm table in `README.md` gives every size.

## Limits

- One seed per size and one machine.
- The rate sweep at fixed KV (Arm B) is reported separately.
- The power state matched across sizes: mean GPU power 144.7 to 149.6 W per cell, with no power-check flags.
