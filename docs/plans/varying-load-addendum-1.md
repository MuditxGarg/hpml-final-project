# Addendum 1 to the varying-load pre-registration

Written 2026-11-23 at about 01:00 (US Eastern), after both calibrations and before any cell of the experiment started. It fills in the values that [varying-load.md](varying-load.md) left to the calibration, and records the setup as run. Nothing in the pre-registration is changed.

## Machine

- Insomnia, node `ins093`, one NVIDIA RTX A6000, interactive session `srun -A edu -p short --gres=gpu:A6000:1 -t 0-08:00 -c 4 --mem=32G` (job 14061868). All later sessions request `ins093`.
- vLLM 0.32.0+cu129 and torch 2.13.0+cu129 from Peiyan's offline wheelhouse (`/insomnia001/depts/edu/users/ps3558/latte-real-answer-20261112/wheelhouse`, copied), installed with `cluster/requirements-offline.lock` (identical to Peiyan's). Server command as in the pre-registration. Both server starts reported the required KV cache of 55,664 tokens, or the script would have stopped.
- The power limit was not changed (no root); `power-before.txt` and `power-after.txt` of every session record it.

## Inputs

- `prompts.json` rebuilt from public MATH-500 with the Qwen3-1.7B tokenizer at revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`, following `colab_recover_features.py`, written with sorted keys. SHA-256 `ebc248cc3bfefd01eb7a2620cdebdddd6dc6ce213f7f8f437957be6cdc782dca`, identical to the 4080 calibration's `prompts_sha256`. All 150 prompts stored in `plan.json` match it exactly.
- `plan.json`: the 150-question proportional cohort, plan seed 20261119, from `docs/results/2026-11-16-representative-cohort-4080/cohort/plan.json`.
- `policies.json`: from `docs/results/2026-11-22-controller-150q-three-seeds-4080/policy/policies.json`, unchanged.
- `lengths_v2.json`: `tcr_pipeline_full/tcr_pipeline/tcr_results/main/lengths_v2.json`.

## Calibration

`13_sustained_calibration.py`, reference budget 1024, default ladder (fractions 0.3 to 1.3 of the burst anchor), default selection rule.

| Seed | Idle p95 | Targets (tight, loose) | Anchor | Light (rung) | Contended (rung) |
|---|---|---|---|---|---|
| **1042 (used)** | 6.832 s | **13.664 s, 27.327 s** | 2.812 req/s | **1.968 req/s (3)** | **3.655 req/s (7)** |
| 42 (check) | see `calibrate-seed42` | | 2.979 req/s | 2.085 req/s (3) | 3.872 req/s (7) |

- Both seeds freeze the same rungs. Their rates differ by about 6% because the anchor burst did.
- **Every rung of both ladders was stable, with no waiting queue.** The contended rate is the top of the ladder, chosen because its p95 (14.50 s, seed 1042) exceeds the tight target, not because requests queued. Background traffic alone is only mildly contended on this machine. Pressure in the experiment comes from expensive target actions filling the KV cache. The interpretation must say this.
- The loose target is 27.3 s, against 41.8 s on the 4080, while the `kv-ladder` thresholds were frozen on 4080 runs. As stated in the pre-registration, this is part of what is tested and is not adjusted for.

## Derived values

- Target fraction `min(0.05, 150 / (1200 × 3.6551))` = 0.03420, rounded **down** to **0.0341** so that the window holds four full phases.
- Window 150 / (0.0341 × 3.6551) = **1,203.5 s**. Target rate 0.1246 jobs/s, close to the 4080's 0.1231 jobs/s.
- Phases per block: four of 300 s plus 3.5 s at the end, in the order of the pattern.

## Setup incidents

- The first seed 42 calibration stopped at once: the script reused its temporary directory within one session, and the calibration refused to overwrite the earlier `run` directory. No measurement was made. Its setup logs are kept in `results/failed-seed42-attempt`. The script now names each run's directory with the job id and a timestamp. The rerun completed.

## First blocks

```sh
MODE=run SEEDS=20261123 PATTERNS='lc=light:300,contended:300 cl=contended:300,light:300' \
  TARGET_FRACTION=0.0341 bash run_varying_load.sbatch
```
