# KV-saturation test on the RTX 4080 Laptop, Qwen3-1.7B (DRAFT, not frozen; written 2026-11-30 before any data)

## Question

Across four GPUs, width `(4,0)` collapsed under contention only where the contended background alone filled the KV cache:
- **A100 and L4:** the control cell reached KV max 1.0, with preemptions.
- **A6000 and the 4080 at its 2026-11-29 state:** KV max 0.92 to 0.95, with no preemptions.

That is a correlation over four GPUs. The calibration rule places each GPU's contended rate at a different depth of saturation, so the GPU and the saturation level are confounded.

This test manipulates **KV pressure on one GPU** and holds everything else fixed. If pressure is the cause, width should collapse once the background saturates the cache, at the same GPU, model and code.

## Two manipulations (both on the 4080, same server process family, same code commit)

### Arm A: KV capacity at a fixed background rate

- **Background rate:** fixed at the 2026-11-29 contended rate, 2.521 req/s.
- **KV cache size:** pinned to three sizes, about **28,000, 40,000 and 55,664 tokens**. The exact byte values are to be computed at 114,700 bytes per token and confirmed from the vLLM log line.
- **Why only downwards:** the laptop cannot go above 55,664 tokens; it is the memory limit at 0.85 utilisation.
- **What it isolates:** same compute, same request stream, only memory changes. This is the cleanest test of the cause.

### Arm B: background rate at a fixed KV capacity

- **KV cache size:** 55,664 tokens.
- **Background rate:** five fixed rates between light and above contended, labelled with `--rates`. For example 1.26, 1.89, 2.52, 2.90 and 3.28 req/s (0.5, 0.75, 1.0, 1.15 and 1.3 × contended).
- **What it shows:** whether width degrades smoothly with load or collapses at a knee where control KV max reaches 1.0.
- **Caution:** rates above contended may exceed the stable range. The calibration found rung instability above the contended rung, so any rate that fails transport is reported, not dropped.

## Entries and fixed settings

- **Entries:** control, `(1,0)`, `(4,0)`, `(1,2048)`, and `kv-ladder` (frozen 2026-11-16, unchanged). `mix-kv-ladder` is omitted to save time; this is a cause test, not a controller comparison.
- **Inputs, unchanged from all 1.7B runs:**
  - cohort `matched-real-answers-plan-150q-proportional-seed20261119` and its gold answers;
  - `lengths_v2.json`, `prompts.json`, reference budget 1024;
  - latency targets from the 2026-11-29 recalibration (tight 21.39 s, loose 42.78 s), held fixed in every arm so on-time means the same thing everywhere.
- **Seeds:** 20261501 onwards, a new range.
- **Minimum:** 1 seed per setting, with a second seed if time allows. Arm A gives 3 settings × 5 cells and Arm B gives 5 × 5 cells, so 40 cells at about 22 to 26 min each, about 16 h for one seed.
  - Arm A first, since it is the decisive arm: about 6 h.

## Pre-stated predictions (the analysis rule; written before data)

- **P1 (Arm A):**
  - at 55,664 tokens, `(1,0)` minus `(4,0)` stays within noise, as on 2026-11-29;
  - at the smallest KV size where the **control** cell reaches KV max 1.0 with preemptions, `(1,0)` minus `(4,0)` is above zero, with the interval excluding zero.
- **P2 (Arm B):**
  - `(1,0)` minus `(4,0)` is near zero at rates where control KV max is below 1.0;
  - it turns positive at the first rate where control KV max reaches 1.0.
- **P3:** depth `(1,0)` minus `(1,2048)` is positive at every contended setting, with or without saturation. Depth's collapse is a latency effect.
- **P4:** `kv-ladder` is not significantly below the best fixed action at any setting. This is the same rule as the cross-GPU study.

**Falsification:** P1 fails if width does not collapse at a KV size where the control saturates, or if it collapses at 55,664 tokens without saturation. Either outcome is reported as found.

## Machine-state rules (as for every 4080 run)

- **Power:** a 10% power check against the block control; record power limit, mean power and throttle reasons.
- **Control p95:** a block whose control p95 is above 1.25 × the median for its setting is rerun once.
- **Server:** the same kernel and power mode for every arm. Restart the server for each KV size, and log the KV line every time.
- **Laptop:** vents clear; record temperature.

## Cost

Laptop only; no cloud spend. It needs the laptop GPU for about 6 h (Arm A) to 16 h (both arms), in windows the user frees.
