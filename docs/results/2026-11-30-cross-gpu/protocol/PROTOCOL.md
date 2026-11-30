# Cross-GPU comparison: RTX 4080 Laptop, RTX A6000, A100 and L4 (written 2026-11-29, before any 4080, A100 or L4 data of this study)

## Study question

How do depth and width of test-time compute interact with serving load on four GPUs? Does a controller frozen on one GPU (the 4080) transfer to the others without retuning?

This builds on the 4080 results so far:
- depth collapses on latency under contention;
- whether width collapses depends on the machine state;
- `kv-ladder` ties the best fixed action at lower cost.

## Per-GPU procedure (same for every GPU)

1. **Server.**
   - Qwen3-1.7B at revision 70d244cc, BF16, `--max-model-len 5120`, `--gpu-memory-utilization 0.85`, prefix caching, `--max-num-seqs 128`, seed 20261104.
   - **KV cache pinned to 55,664 tokens** (`--kv-cache-memory-bytes 6384689000`), so the frozen KV-fraction thresholds mean the same thing on every GPU.
   - Every session checks the KV size and the GPU model, and records the GPU UUID, the power limit, mean power and throttle reasons.
   - Code: commit `a49412d` and the lock `cluster/requirements-offline.lock`. The 4080 uses its local CUDA 13.0 build of the same versions; this is recorded.
2. **Calibration** with the 2026-11-15 settings and seed 1042. The rule selects the light and contended rates; they are never picked by hand.
   - The 4080 uses its 2026-11-29 recalibration at the current machine state.
   - The A6000 uses its 2026-11-28 calibration.
3. **Constant-rate matched runs** at the GPU's light and contended rates.
   - Cohort `matched-real-answers-plan-150q-proportional-seed20261119` with its gold answers.
   - **Seeds 20261301, 20261302, ...**, the same list on every GPU, used in order.
   - **Core entries:** control, `(1,0)`, `(4,0)`, `(1,2048)`, `kv-ladder` and `mix-kv-ladder`. Policies are unchanged from `policy-kv-ladder-and-mixture-4080-20261116`.
   - The A6000 runs the A6000 protocol (`insomnia-a6000/PROTOCOL.md`), a superset that also has `queue-ladder`, `kv-depth-only` and `kv-width-only`.
   - **Minimum seeds per GPU:** 2 for the A100 and L4 (budget), 1 or more for the 4080 at the current state, and 5 for the A6000.

## Questions (primary metric: correct within the loose target of that GPU's calibration)

Each is answered **per GPU**, with paired 95% intervals over questions. GPUs are never pooled.

1. **Load flip.** At the light rate, is `(1,0)` below the better of `(4,0)` and `(1,2048)`? At the contended rate, is `(1,0)` above both? This is the four-interval rule of the A6000 protocol. Report which of depth and width loses under contention on each GPU.
2. **Transfer of the frozen controller.** `kv-ladder` minus the best fixed action at each rate.
   - "Tracks" if the interval includes zero or is above it.
   - "Beats" if it is entirely above zero.
   - "Fails" if it is entirely below zero.
3. **Cost.** `kv-ladder` minus the best fixed action in correct within loose per GPU-second, and `(1,0)` per GPU-second, per rate.
4. **Mechanism, descriptive, side by side:**
   - calibration capacity (the contended rate and idle p95);
   - preemptions, KV maximum, waiting maximum and background p95 per cell;
   - GPU power state;
   - the KV fluid model (`kv_fluid_model.py`) fitted on that GPU's calibration and scored on its matched cells.
5. **Always reported:**
   - the `mix-kv-ladder` baseline;
   - the tight target;
   - transport completion and answer validity, kept separately.

## Machine-state rule

As for #11, per GPU:
- a power check at 10% against the block control;
- a control background p95 above 1.25 × the run median.

A flagged block is rerun once with the same seed if budget allows. Otherwise it is reported with the flag.

## Cloud budget and safety

- GCP spot VMs, one GPU at a time per project.
- Every VM gets a maximum run time and powers itself off at the end.
- Budget alerts are in place. Total GCP spend for this study stays under about $120 of the $200.
- If an L4 or A100 is unavailable (stockout), that GPU is reported as not measured. No other GPU is substituted under its name.
