# Controller v3, `kv-switch`: frozen live test (written 2026-12-02 02:23 EST by the file clock, before any kv-switch data; posted on #30 at 07:25 UTC)

## Why (evidence from earlier runs, seeds 20261301-05; none of them is a test seed here)

1. **Width never wins on target accuracy.** At the light rate depth `(1,2048)` is best or tied on all four GPUs (4080 116 vs 116, A6000 115.4 vs 111.6, A100 114.0 vs 113.5, L4 118 vs 112 correct of 150). Under contention `(1,0)` ties or beats `(4,0)` everywhere.
2. **Width and depth harm the background under contention; `(1,0)` does not.** Background share within the tight target, contended: 4080 `(1,0)` 0.669, `(4,0)` 0.186, `kv-ladder` 0.284; A6000 0.595 / 0.216 / 0.240; A100 0.394 / 0.026 / 0.134 (`kv-ladder` also drops loose attainment to 0.881).
3. **`kv-ladder` gives width under contention** (66% of A6000 contended jobs), because its instantaneous KV readings mostly fall between its 0.5 and 0.8 limits.
4. **A 60 s mean of KV usage separates the two loads almost perfectly**, and the midpoint of the calibration's light and contended rung KV means is a usable limit: simulated on the logged cells of seeds 20261301-05, the switch would pick depth for 93-100% of light jobs and `(1,0)` for 99-100% of contended jobs on every GPU.

## Policy (frozen in `<gpu>/policies.json`; derivation in `<gpu>/freeze.json`)

`kv-switch`: `(1,2048)` if the mean KV usage of the last 60 s is below the GPU's limit, else `(1,0)`. Never width. Limit = midpoint of that GPU's calibration KV means at its light and contended rungs, computed by `freeze_kv_switch.py` from the calibration alone: 4080 0.3721, A6000 0.3617, A100 0.4838.

Each `policies.json` is the frozen v2 set (`qkv-ladder`, `qkv-ladder-random`, `kv-ladder`, `mix-kv-ladder`, unchanged) plus `kv-switch`, so v2 and v3 run in the same blocks on the same seeds, beside control, `(1,0)`, `(4,0)` and `(1,2048)`.

## Data, seeds and machines

As in the v2 protocol: 150-question cohort, seeds 20261701 onwards, each GPU's own calibration, KV pinned at 55,664 tokens, never pooled. A6000 and the 4080 first, then the A100 if a VM is available.

## Pass rule (per GPU and rate; primary metric correct within the loose target, paired 95% bootstrap intervals)

- **S1, no loss:** `kv-switch` minus the best fixed action at that rate has an interval that includes zero or lies above it, at both rates.
- **S2, less harm than kv-ladder under contention:** background share within the tight target is higher for `kv-switch` than for `kv-ladder` in every contended block (block-level comparison, reported with the per-block values).
- **S3, cheaper than kv-ladder under contention:** `kv-switch` correct within loose per GPU-second minus `kv-ladder` is above zero (interval excludes zero).

`kv-switch` passes on a GPU if S1 holds at both rates and S2 and S3 hold. Reported as found, including failures. The switch is expected to equal `(1,2048)` at light and `(1,0)` under contention; its value lies in needing no knowledge of the current load, which the time-varying and intermediate-rate tests (later, separate protocol) examine.
