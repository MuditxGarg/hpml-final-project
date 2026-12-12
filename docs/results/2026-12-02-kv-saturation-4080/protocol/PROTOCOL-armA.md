# KV-saturation test, Arm A, RTX 4080 Laptop, Qwen3-1.7B (FROZEN 2026-12-02 02:17 EST by the file clock, before the first cell started; posted on #28 at 07:16 UTC)

This freezes Arm A of `PROTOCOL-draft-20261130.md` (copied here unchanged). Arm B is not frozen yet; it runs only if time remains after Arm A and the v2 test, with its own frozen note.

## Settings fixed for this arm

- Server: Qwen3-1.7B BF16, vLLM 0.32.0, flags as in every 4080 run, `--gpu-memory-utilization 0.85`, KV pinned by bytes:
  - 28,000 tokens: 3211364000 bytes; 40,000 tokens: 4587620000 bytes; 55,664 tokens: 6384689000 bytes.
  - The server is restarted for each size. A size whose log line does not show the intended token count is not run.
- Order of sizes: 28,000, then 40,000, then 55,664.
- Background: one rate for all three, `--rates contended=2.520957024463581` (2026-11-29 recalibration, `sustained-calibration-4080-20261129-seed1042-power175`).
- Latency targets and target job rate: from that calibration (loose 42.78 s, tight 21.39 s), the same for every size.
- Entries: control, `(1,0)`, `(4,0)`, `(1,2048)`, `kv-ladder` (frozen 2026-11-16, file `policies-kv-ladder-only.json`).
- Cohort, gold, lengths and prompts: as in the draft. Seed 20261501 for every size, so all sizes replay the same background trace and target schedule.
- Power limit at freeze: 175 W (default 115 W). GPU idle at 28 W.

## Analysis rule (unchanged from the draft)

P1: at the smallest size whose control cell reaches KV max 1.0 with preemptions, `(1,0)` minus `(4,0)` (correct within loose) is above zero with the 95% interval excluding zero; at 55,664 tokens it stays within noise unless that control also saturates. P3: `(1,0)` minus `(1,2048)` is positive at every size. P4: `kv-ladder` is not significantly below the best fixed action at any size. Mechanism numbers (control KV max, preemptions, waiting max) are read from the control cell's server log of each size. Every outcome is reported as found.

## Addendum, 2026-12-02 (posted on #28 and #30 at 07:17-07:18 UTC; written before any cell of this test was scored or read)

Secondary metric, reported for every entry beside the primary one: **harm to the background stream**, the share of background requests finishing within the tight and the loose target, and background p95, each against the block's control cell. Reason: in the cross-GPU data (2026-11-29/30) entries that tie on target accuracy differ strongly in background attainment, e.g. A100 contended `kv-ladder` 0.134 within tight against 0.394 for `(1,0)`. The primary metric and the pass rules above are unchanged; harm does not enter them.
