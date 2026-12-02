# Insomnia RTX A6000: calibration and constant-rate replication (issues #14 and #15). Written 2026-11-28, before any A6000 data.

Nothing below changes after the calibration starts. Deviations go into `DEVIATIONS.md` next to this file, with the reason, before the affected data is looked at. A6000 results are never pooled with laptop results.

## Machine and server
- Insomnia, one RTX A6000 (48 GB) per job, requested as `--gres=gpu:A6000:1`. Jobs refuse any other GPU model and record the node and GPU UUID.
- Software: `cluster/requirements-offline.lock` (vLLM 0.32.0 and torch 2.13.0 built for CUDA 12.9, because the node driver does not support CUDA 13). The laptop runs used the CUDA 13.0 build of the same versions. This is recorded, not corrected.
- Server flags as on the laptop: Qwen3-1.7B at revision 70d244cc, BF16, `--max-model-len 5120`, `--gpu-memory-utilization 0.85`, prefix caching, `--max-num-seqs 128`, seed 20261104.
- **KV cache pinned to the laptop size:** `--kv-cache-memory-bytes 6384689000`. That is 114,688 bytes per token for this model, which gives 55,664 tokens. Every job must report exactly 55,664 tokens, or it refuses to run.
  - Reason: the laptop finding is that the cheaper action flips because the KV cache fills. The frozen `kv-ladder` thresholds are fractions of that cache.
  - Keeping the same KV budget isolates one change, a faster GPU with more bandwidth, and makes the frozen controller a true out-of-sample transfer.
  - Left at its default size, the A6000 cache would hold about 320,000 tokens. At `--max-num-seqs 128` that cache cannot fill, so the comparison would test a different bottleneck.
  - A default-memory run is a separate, later experiment with its own protocol. It is not part of this one.

## Step 1: smoke job (code check, no results reported)
- 5-question sanity plan, seed 20261299, schedule `step`, entries `(1,0)` and `kv-ladder`, the laptop calibration file (inputs only, no claims).
- Pass if: the KV log shows 55,664 tokens; the GPU check passes; NVML samples have power, clocks and throttle reasons; a SIGTERM (`scancel --signal=TERM`) records `interrupted`; a second job resumes the run to `complete`; `score` runs.

## Step 2: sustained calibration on the A6000
- Same settings as the laptop calibration with seed 1042: reference budget 1024, the same lengths and prompts, fractions 0.3, 0.5, 0.7, 0.85, 1.0, 1.15 and 1.3 of the anchor burst, anchor burst 64, idle reps 24, warm-up 60 s, duration 180 s, target multipliers 2 and 4, and the same stability and selection rule.
- The light and contended rates and the latency targets are whatever the rule selects, frozen for every A6000 run. If the rule selects no contended or no light rate, stop and write it down; rates are never picked by hand.

## Step 3: constant-rate replication (150 questions)
- Cohort: `matched-real-answers-plan-150q-proportional-seed20261119` with its gold answers.
- Seeds **20261301 to 20261305**. No earlier run has used them. Rates are the A6000 light and contended rates.
- Entries, all in the same randomised block: control, `(1,0)`, `(4,0)`, `(1,2048)`, `kv-ladder`, `mix-kv-ladder`, and the issue #12 baselines `queue-ladder`, `kv-depth-only` and `kv-width-only`.
  - All policies come from `policy-baselines-4080-20261128/policies.json`.
  - `kv-ladder` and `mix-kv-ladder` are unchanged from 2026-11-16.
  - `queue-ladder` is frozen on the waiting-requests signal from the same 4080 runs and seeds as `kv-ladder`.
  - The two ablations are `kv-ladder` with one rung removed.
  - Added 2026-11-28, before any A6000 data existed.
- That gives 10 blocks of 9 cells. Two runs on two GPUs at once: run A with seeds 20261301 to 20261303 and run B with 20261304 and 20261305. They are assembled for scoring.

## Questions and decision rules (primary metric: correct within the loose target)
1. **Does the best fixed action flip with load?** It replicates if, at the light rate, `(1,0)` is below the better of `(4,0)` and `(1,2048)` with a paired 95% interval excluding zero, and at the contended rate `(1,0)` is above both with both intervals excluding zero. That is the same four-interval pattern as on the laptop. Any other outcome is reported as not replicated, with the intervals.
2. **Does the frozen controller track the best fixed action?** Report `kv-ladder` minus each fixed action at each rate. It "tracks" at a rate if its interval against the best fixed action at that rate includes zero or is above it. It "beats" only if the interval is entirely above zero.
3. **Baselines (secondary, issue #12).** Report `kv-ladder` minus `queue-ladder`, `kv-depth-only` and `kv-width-only` at each rate, with intervals. No pass rule; these say whether the KV signal and both rungs matter.
4. Always reported beside these: the `mix-kv-ladder` baseline, the tight target, per GPU-second values, background p95, preemptions, KV maximum and waiting maximum per cell, and transport completion and answer validity separately.

## Machine-state rule (as for #11)
- Power check at 10%. A block with a flagged cell is rerun once with the same seed after the full run. The rerun is used only if it has no flagged cell.
- A block whose control background p95 is more than 25% above the median control p95 of the run is treated the same way.
- Nodes are shared with other users' jobs. The node of every session is recorded and reported.

## Later (separate protocols)
- A time-varying replication on the A6000 with the #11 protocol, written after #11 is scored.
- A default-memory A6000 run.
