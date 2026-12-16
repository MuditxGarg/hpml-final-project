# Does the binding server limit change the headroom? A100, changing load

Written 2026-12-16 before any run of this test.

## Question
In the 12-02 A100 changing-load run the server (limit 128 requests, KV pinned to 55,664 tokens) reached both limits: 128 running requests and full KV cache with preemptions. This test changes only `--max-num-seqs`.

## Design
- One A100 40GB VM. Same plan, questions, lengths, prompts, calibration, rates, latency targets and frozen `kv-switch` limit (0.4838) as the 12-02 run. All were set at limit 128 and are reused unchanged.
- Arms: request limit 64, 128, 256. Fresh seeds 20261901, 20261902, 20261903; the same seed gives the same trace in every arm.
- Arm order per seed: 128,64,256 / 64,256,128 / 256,128,64. Each arm and seed starts a fresh server.
- Entries: control, (1,0), (4,0), (1,2048), kv-switch. Square schedule, 205 s phases.

## Manipulation check (read first)
Predicted: from 256 to 128 to 64, preemptions fall and time with waiting requests rises. If 64 does not cut preemptions sharply against 128, the arms did not change which limit binds and the headroom comparison is not interpreted.

## Measures, per arm
- Primary: headroom = per-load-level hindsight best fixed action minus best single fixed action, correct within the loose target over the whole window, 95% bootstrap interval over questions with seeds kept together.
- `kv-switch` minus the best single fixed action, same interval. Pass in an arm: interval above zero.
- Difference in headroom, 64 minus 128, paired by question.
- Preemptions, waiting, KV maximum, background share within the tight target.

## Predictions
- Headroom at 64 is not larger than at 128. (Weakly held.)
- `kv-switch` chooses depth more often in contended phases at 64 than at 128, because a capped server holds less KV while requests wait outside it.

## Limits of this test
Three seeds, one GPU type, one VM. The interval on the headroom difference will probably be wide: this tests the mechanism. No rerun or rule change after results are seen.
