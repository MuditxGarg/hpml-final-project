# Reading the switching-load run, RTX A6000, 2026-11-30

This file is written by hand. Every number is copied from the generated [README.md](README.md) or from `run/summary.json` and `run/scored.jsonl`, all built from logged runs. Hardware: NVIDIA RTX A6000 (48 GB) on Insomnia, vLLM 0.32.0+cu129, Qwen3-1.7B in BF16, KV cache pinned to the 4080's 55,664 tokens. Do not pool with another machine.

The protocol was fixed before the run in the [pre-registration](../../plans/varying-load.md), [addendum 1](../../plans/varying-load-addendum-1.md) (calibration and derived values) and [addendum 2](../../plans/varying-load-addendum-2.md) (node change, power, a failed setup attempt). Nothing below changes it.

## What was run

- The 150-question cohort (plan seed 20261119), seeds 20261123, 20261124 and 20261125. Each seed ran one block per pattern:
  - `lc`: light 300 s, contended 300 s, repeated;
  - `cl`: contended 300 s, light 300 s, repeated.
- Light 1.968 req/s and contended 3.655 req/s, from the A6000 calibration (seed 1042). Latency targets: tight 13.7 s, loose 27.3 s. Window 1,203.5 s per cell.
- Entries in every block, on the same background trace and target schedule: a control, `(1,0)`, `(4,0)`, `(1,2048)`, and the frozen `kv-ladder` and `mix-kv-ladder` from the [4080 controller run](../2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md), unchanged.
- Each target job belongs to the phase its scheduled arrival falls in. Jobs arriving within 27.3 s of a change of rate form a separate `transition` segment. They still count in the primary result.
- All six blocks completed every cell. No target job timed out, errored or was dropped. Jobs with no boxed answer count as wrong (42 and 41 for `(1,0)`, up to 12 for the others, none for `(1,2048)`).
- Every cell averaged 298.0 to 298.9 W against a 300 W limit, so no block was flagged by the 10% power rule and none was repeated.

## Result 1: the controller does not beat the best fixed action

Pass rule: `kv-ladder` minus the best fixed action of the pattern, correct within the loose target, 95% paired interval over questions entirely above zero. The best fixed action, chosen on this run, is `(4,0)` for both patterns.

| Pattern | `kv-ladder` | `(4,0)` | Difference | 95% interval | Passed |
|---|---|---|---|---|---|
| `cl` | 0.709 | 0.718 | -0.009 | [-0.051, +0.033] | no |
| `lc` | 0.711 | 0.722 | -0.011 | [-0.056, +0.033] | no |

**Verdict: not established on either pattern.** The intervals put the controller's gain at no more than 3.3 points and its loss at no more than 5.6 points.

All entries, 450 jobs each:

| Pattern | `(1,0)` | `(4,0)` | `(1,2048)` | `kv-ladder` | `mix-kv-ladder` |
|---|---|---|---|---|---|
| `cl` | 0.678 | 0.718 | 0.582 | 0.709 | 0.633 |
| `lc` | 0.680 | 0.722 | 0.602 | 0.711 | 0.656 |

## Result 2: no switching policy over these actions had room to win

The per-phase hindsight reference gives each phase the fixed action that scored best in it on this run. It is an upper bound, not deployable.

| Pattern | Hindsight choice (light, contended) | Hindsight | Minus `(4,0)` | `kv-ladder` minus hindsight |
|---|---|---|---|---|
| `cl` | `(4,0)`, `(4,0)` | 0.718 | 0 | -0.009 [-0.049, +0.033] |
| `lc` | `(1,2048)`, `(1,0)` | 0.727 | +0.004 [-0.036, +0.044] | -0.016 [-0.047, +0.016] |

- The gap between hindsight and the best fixed action is 0 and 0.004. On this machine, one fixed action is as good as switching once per phase with perfect knowledge.
- The pre-registration's descriptive ratio, the controller's share of that gap, is undefined when the gap is zero and is not reported.

## Result 3: load matters, but `(4,0)` absorbs it

Correct within the loose target by segment. Each segment of a pattern holds different jobs, so compare across a row, not between rows.

| Segment | Jobs per entry | `(1,0)` | `(1,2048)` | `(4,0)` | `kv-ladder` | `mix-kv-ladder` |
|---|---|---|---|---|---|---|
| `cl` light | 180 | 0.733 | 0.744 | 0.783 | 0.778 | 0.750 |
| `cl` contended | 195 | 0.631 | 0.400 | 0.667 | 0.636 | 0.503 |
| `cl` transition | 75 | 0.667 | 0.667 | 0.693 | 0.733 | 0.693 |
| `lc` light | 195 | 0.646 | 0.759 | 0.738 | 0.764 | 0.738 |
| `lc` contended | 180 | 0.722 | 0.428 | 0.722 | 0.694 | 0.572 |
| `lc` transition | 75 | 0.667 | 0.613 | 0.680 | 0.613 | 0.640 |

- **Depth breaks under contention.** Latency of `(1,2048)` target jobs, median: 18.9 s in light phases, with none over the loose target. In contended phases the median is 27.3 s, and 50% of jobs are over the target. Its score falls from about 0.75 to about 0.41.
- **Width holds.** `(4,0)` has a median latency of 6.3 s light and 9.0 s contended, with 16% of contended jobs over target. It scores highest or within noise of `kv-ladder` in every segment.
- In every steady segment, `kv-ladder` is within noise of `(4,0)`. Paired, `(4,0)` minus `kv-ladder` is:
  - `cl` light +0.006 [-0.065, +0.084], `cl` contended +0.031 [-0.022, +0.084];
  - `lc` light -0.026 [-0.097, +0.041], `lc` contended +0.028 [-0.023, +0.079].
- The transition segments (63 questions) are too small to separate any two entries.

## What the controller chose

All 900 `kv-ladder` jobs, both patterns together:

| Segment | `(1,2048)` | `(4,0)` | `(1,0)` |
|---|---|---|---|
| light | 375 | 0 | 0 |
| contended | 75 | 264 | 36 |
| transition | 98 | 48 | 4 |

It thinks whenever the cache has room and mostly falls back to width under contention, as on the 4080. Its 75 `(1,2048)` choices in contended phases are the ones that cost it most, since depth misses the target half the time there.

## Result 4: load awareness beats load-blind mixing

`kv-ladder` minus `mix-kv-ladder` (the same actions in roughly the same shares, assigned by hash):

| Pattern | Whole pattern | Contended segment | Light segment |
|---|---|---|---|
| `cl` | +0.076 [+0.033, +0.118] | +0.133 [+0.068, +0.199] | +0.028 [-0.033, +0.091] |
| `lc` | +0.056 [+0.020, +0.091] | +0.122 [+0.052, +0.191] | +0.026 [-0.020, +0.071] |

The whole advantage comes from the contended phases, where the mixture keeps sending more than half of its jobs (245 of 450 per pattern) to depth. Reading the load helps. It does not help enough to beat the one fixed action that never needed it.

## Secondary results

None of these can change the verdict.

- **Tight target (13.7 s).** `(1,0)` leads with 0.651 on both patterns. `kv-ladder` scores 0.364 and 0.358, because depth takes about 19 s even in light phases. The thresholds suit the loose target only, as on the 4080.
- **Per attributed GPU-second.** `(1,0)` leads with 2.65 and 2.61 correct within loose per GPU-second, against 1.00 and 1.02 for `kv-ladder` and 0.76 and 0.75 for `(4,0)`.
- **Cost to everyone else.** Every background request finished within the loose target in every cell. Background p95 was 14.1 to 14.9 s in the control cells and up to 19.1 s with target traffic. Preemptions appear only in the `lc` blocks of `(4,0)`, `(1,2048)`, `kv-ladder` and `mix-kv-ladder` (up to 283 per cell) and in the `cl` blocks of `(4,0)` (up to 36). `(1,0)` never caused one.

## Against the 4080

At the 4080's constant contended rate, `(4,0)` scored 0.520 within its loose target (41.8 s) and `(1,0)` scored 0.684. No fixed action was best at both rates there, which is what gives a controller room. On the A6000, `(4,0)` stays within noise of the best entry in contended phases (0.667 and 0.722), so that room is gone.

The two machines differ in more than memory. The KV cache is pinned to the same size, but the A6000 computes faster, its calibrated rates and targets are its own, and its phases last 300 s rather than a whole run. This run cannot say which difference closes the gap.

## What this establishes

1. On this setup, the frozen `kv-ladder` controller does not beat the best fixed action `(4,0)` under light/contended switching. Its gain is at most +3.3 points (95%).
2. No once-per-phase switching between `(1,0)`, `(4,0)` and `(1,2048)` could have beaten `(4,0)` by more than 0.4 points (point estimate). The limit is the action set on this machine, not the controller.
3. Choosing by KV-cache load beats load-blind mixing by 5.6 and 7.6 points, all of it in contended phases.

## Caveats

- **Three nodes.** Seeds ran on `ins093`, `ins089` and `ins084` (addendum 2). Every paired comparison is within one block on one GPU, but pooling across seeds pools nodes. Power was matched within and across nodes (298.0 to 298.9 W).
- **Synthetic background.** The background is the calibrated synthetic stream with `ignore_eos`, not other users' real answers.
- **Intervals resample questions only.** With three seeds they say little about run-to-run variation of the server.
- **Mild contention.** The A6000 calibration never produced a waiting queue in background traffic alone (addendum 1). Contention here comes from target jobs filling the KV cache on top of the background.
- **Code version.** The manifest records commit `ddc082c` with uncommitted changes. The harness used is the version committed with this folder: `matched_real_answers.py` with switching-load support, and `run_varying_load.sbatch` with the port fix used for seed 20261125. The script for seeds 20261123 and 20261124 differed only in its fixed port 8001.
- **Phase segments hold different questions.** Each phase of a pattern receives a different subset of the cohort. Compare entries within a segment only.
