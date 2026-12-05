# KV fluid model

`kv_fluid_model.py` predicts the mean KV-cache usage of a matched cell from its offered workload and two machine constants measured during sustained calibration. Its purpose is to explain and anticipate the collapse seen in the [profiling pass](profiling-pass.md): expensive actions hurt everyone once the KV cache fills, and that point depends on how long sequences are, not only on how many tokens are generated (issue #13).

## Model

A decode step takes `tau` seconds and advances every running sequence by one token. Two forms are fitted:

- `kv`: `tau = a + k * K`, where `K` is the number of resident KV tokens;
- `seq`: `tau = a + k * R`, where `R` is the number of running sequences.

A sequence with prompt `P` and output `L` is resident for `L * tau` seconds and holds `P + L/2` tokens on average. With offered demands over the scheduled duration `T`,

- `G = sum(L) / T` (tokens per second),
- `W = sum(P * L + L^2 / 2) / T` (token-squared per second),

Little's law gives `R = G * tau` and `K = W * tau`. For the `kv` form this solves to `tau = a / (1 - k * W)`, and the predicted KV usage is `W * tau / C`, where `C` is the capacity in tokens. When `k * W >= 1`, the model predicts that the cache cannot hold the offered load.

The `L^2 / 2` term separates depth from width. One sequence of 2,000 tokens offers the same tokens as four of 500, but more than three times the token-squared demand, so it fills the cache faster.

## Fit and test

- **Fit:** `a` and `k` by least squares on the stable rungs of background-only sustained calibrations. No matched cell is used to fit.
- **Test:** every completed constant-rate cell of the given matched runs, with all actions, policies and controls. `G` and `W` come from the request rows of each cell:
  - target sequences: prompt and output tokens per stage, as reported by the server;
  - background sequences: the fixed output length, plus the mean background prompt from the server's prompt-token count.
- **Reported:**
  - the error and bias of the predicted KV mean against the measured mean;
  - how well the prediction separates cells with preemptions, and cells whose background p95 exceeds a latency limit (AUC);
  - counts per band of predicted usage.

```sh
python kv_fluid_model.py --calibration CAL_DIR [CAL_DIR ...] --matched RUN_DIR [RUN_DIR ...] \
  --capacity-tokens 55664 --late-s 41.835 --output NEW_DIR
```

Give each block once: do not pass an assembled run together with the runs it was assembled from.

## Limitations

- Background-only calibration traffic has one request class, so running sequences and KV tokens rise together there. The two forms cannot be told apart on calibration data alone.
- The model predicts means, not tails. It does not model prefill, scheduling, or the extra work after a preemption, so it under-predicts latency near collapse.
- Output lengths are taken from the cell's own rows. They depend on the answers, not on load, but predicting an action that has not been run yet needs expected lengths from the labels.
- Schedule cells are skipped, because their demand changes within the cell.

## Tests

`tests/test_kv_fluid_model.py` covers the fit, the fixed point, overload, the depth-versus-width demand, the background prompt split, the AUC, and a small end-to-end run.
