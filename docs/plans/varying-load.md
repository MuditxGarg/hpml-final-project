# Pre-registration: the load-adaptive controller under switching load

Written 2026-11-22, before any run of this experiment. Every choice below is fixed now. A change after the first cell starts goes into a dated addendum in this folder, with its reason, and the result is reported both ways where possible.

## Question

At a constant background rate, the best fixed action is already optimal, so a controller can at most tie it. The [three-seed controller run](../results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md) found that `kv-ladder` stays within noise of the best fixed action at each rate, which one is best flips between light and contended, and "behaviour when load changes during a run" is not established.

When the background rate switches between light and contended within one run, does `kv-ladder` deliver more correct answers within the loose latency target than **every** fixed action on that pattern?

## Machine

- **Default: one NVIDIA RTX A6000 (48 GB)**, a dedicated vLLM 0.32.0 server, Qwen3-1.7B in BF16, with the KV cache pinned to the 4080's size. The server command matches the 4080 runs except for the device:

  ```sh
  VLLM_USE_FLASHINFER_SAMPLER=0 vllm serve Qwen/Qwen3-1.7B --dtype bfloat16 --max-model-len 5120 \
    --gpu-memory-utilization 0.85 --kv-cache-memory-bytes 6384689000 --enable-prefix-caching \
    --max-num-seqs 128 --port 8001 --served-model-name m --seed 20261104
  ```

  The startup log must report a KV cache of **55,664 tokens**. Otherwise the server is restarted and nothing is run. The log is kept with the results. Pinning the cache keeps the `kv-ladder` thresholds (fractions of KV-cache usage) at the same absolute token counts as on the 4080.
- **Calibration on the A6000**: `13_sustained_calibration.py` with the 4080's settings (`--reference-budget 1024`, `tcr_results/main/lengths_v2.json`, the same prompts), two seeds (42 and 1042) as on the 4080. The frozen light and contended rates and the latency targets come from seed 1042, the seed the 4080 runs used. If seed 42 freezes a different rung, both are reported and seed 1042 is still used. The calibration is finished and committed before the first cell of this experiment.
- **Alternative: the RTX 4080 Laptop GPU**, only if the team decides so before any A6000 run. It would reuse the frozen 4080 calibration (`sustained-calibration-4080-20261115-seed1042`: light 1.231 req/s, contended 2.463 req/s, targets 20.9 s and 41.8 s) and the same server command. The decision and its date are written into an addendum. Results from the two machines are never pooled.

## Environment (Insomnia)

The default Insomnia environment has vLLM 0.24.0, which is not used. Every session builds a fresh virtual environment on the compute node from the offline wheelhouse and `cluster/requirements-offline.lock`, which pins `vllm==0.32.0+cu129` and `torch==2.13.0+cu129`. This is the CUDA 12.9 build Peiyan used on `ins091`, and `cluster/cuda129-sources.txt` lists its wheel sources. Nothing runs on the login node.

Once, before the first session, check that the staging directory's wheelhouse holds that build:

```sh
ls ~/varying-load/wheelhouse | grep -E '^(vllm|torch)-'   # expect vllm-0.32.0+cu129 and torch-2.13.0+cu129
```

If it does not, copy Peiyan's wheelhouse from the earlier real-answer staging directory. Do not download other builds.

Every session does the following. `cluster/run_varying_load.sbatch` runs the same steps and refuses to continue when a check fails:

```sh
srun --pty -A edu -p short --gres=gpu:A6000:1 -t 0-08:00 -c 4 --mem=32G /bin/bash   # or sbatch the script
cd ~/varying-load
module load anaconda/2023.09
python -m venv /tmp/$USER-latte/.venv
/tmp/$USER-latte/.venv/bin/python -m pip install --no-index --find-links wheelhouse uv
UV_OFFLINE=1 /tmp/$USER-latte/.venv/bin/uv pip install --python /tmp/$USER-latte/.venv/bin/python \
  --no-index --find-links wheelhouse -r requirements-offline.lock
/tmp/$USER-latte/.venv/bin/python -c 'import vllm; print(vllm.__version__)'            # must print 0.32.0+cu129
/tmp/$USER-latte/.venv/bin/vllm serve --help=all | grep -- --kv-cache-memory-bytes     # must print the flag
```

The server log must then report a KV cache of 55,664 tokens (see Machine). `pip freeze`, the vLLM version, `nvidia-smi`, and the node name go into each session's results.

## Sessions

- `srun`/`sbatch` on `-A edu -p short` grants 8 hours (confirmed 2026-11-22 with an interactive session on `ins093`). One block takes about 2.5 h, so it always runs inside a single session. The harness does not resume a block partway; `--deadline-epoch` (set by the script) skips any block that cannot finish before the session ends.
- Up to two blocks per 8-hour session, never split. A block cut off by the end of a session or by a server failure is discarded and repeated whole, as in Power matching.
- All sessions request the same node with `--nodelist` (the first session's node), so that power and clocks are comparable. If that node is unavailable, another A6000 node is used and the change is recorded in the interpretation.

## Workload

- Questions: the 150-question proportional cohort used by the 4080 controller runs (plan seed 20261119), unchanged.
- Background: the calibrated synthetic stream at reference-budget lengths, as in every matched run.
- **Window**: at least 1,200 s, so that it holds four phases of 300 s. The target fraction is `min(0.05, 150 / (1200 × contended rate))`, computed from the A6000 calibration and written into the first addendum before the run. On the 4080 it is 0.05 (window 1,218 s).
- Warmup 60 s at the first phase's rate, per-job timeout 300 s, metrics every 1 s. These are the harness defaults, as before.

## Load patterns

Two patterns, 300 s per phase, repeated over the window:

| Pattern | Phases |
|---|---|
| `lc` | light 300 s, contended 300 s, light, contended, … |
| `cl` | contended 300 s, light 300 s, contended, light, … |

- Running both orders balances which phase opens the window and which phase gets the leftover seconds at the end.
- Phases are never shorter than 300 s. That is about seven times the 4080's loose target, so most jobs in a phase arrive and finish within it.
- **Phase assignment is by scheduled arrival time.** A target job belongs to the phase its arrival falls in, whatever the load while it runs.
- **Transition window, reported separately**: jobs arriving within the loose target (one target length) before or after a change of rate. They count in the primary result. Steady-phase results leave them out and report them as their own segment.

## Entries

All entries run in every block, in the harness's seeded random order, on the same trace:

- control (background only), `(1,0)`, `(4,0)`, `(1,2048)`;
- `kv-ladder` and `mix-kv-ladder`, copied unchanged from `docs/results/2026-11-22-controller-150q-three-seeds-4080/policy/policies.json`. The thresholds and mixture shares stay frozen. Nothing is retuned for this machine or these patterns.

## Seeds

Three new seeds, never used by a matched run: **20261123, 20261124, 20261125**. Each seed runs one `lc` block and one `cl` block, so the experiment has six blocks.

## Pass rule

- **Primary outcome**: the share of target jobs that are correct and finish within the loose latency target. Every scheduled job is in the denominator; a job with no boxed answer is wrong. This is `correct_within_loose` over all jobs of a pattern, transition jobs included.
- **Best fixed action for a pattern**: the fixed action with the highest primary outcome on that pattern, over its three seeds, chosen on this run. Choosing it after the fact favours the fixed side.
- **`kv-ladder` passes on a pattern** when `kv-ladder` minus the best fixed action is above zero and its 95% interval lies entirely above zero. The interval is a paired percentile bootstrap that resamples questions, 2,000 draws (`pattern_verdicts` in `summary.json`).
- **Verdict**:
  - passes on both `lc` and `cl`: the controller beats every fixed action under switching load on this machine;
  - passes on one: not established, reported as order-dependent;
  - passes on neither: not established.
- Only `kv-ladder` is tested. `mix-kv-ladder` is the load-blind baseline, and its result is reported next to the controller's.

## Upper-bound reference

**Per-phase hindsight** (`hindsight_per_phase`): each phase label takes the fixed action that scored best in that phase on this run, and every job is scored by that action's record.

- It is the best result available from switching between fixed actions once per phase, knowing the outcomes. It is not deployable.
- Each of its phases ran after the same action's earlier phases, not after the action the reference picked for them.
- Reported for the primary outcome and for the tight target. The controller's share of the gap is reported descriptively as (controller − best fixed) / (hindsight − best fixed), with no threshold attached.

## Power matching

The 2026-11-22 run had to repeat its fixed cells because they ran at lower GPU power than the policy cells. This experiment matches power from the start.

- **A6000**: before the first block, set the power limit with `nvidia-smi -pl` to the lowest limit at which an idle-to-contended warm-up does not throttle. Record it with `nvidia-smi -q -d POWER,CLOCK` before each block. If the cluster does not allow changing the limit, record the default and say so.
- Every cell records its mean GPU power (`gpu_power_mean_w`). **A block is flagged when any cell's mean power is more than 10% below the highest cell of that block.** A flagged block is repeated whole, from its first cell, into a new output directory, with the same plan, calibration, trace, policies and code commit, and joined with `assemble`. The original is kept on disk and reported as discarded with its powers.
- A block in which the server process stops is handled the same way. Its partial cells are not used.
- On the 4080, the same 10% rule applies. Blocks run with the laptop on mains power at its highest power mode.

## What is reported

For each pattern, from `summary.json` (`score --transition-s` left at its default, the loose target):

1. Every entry's primary outcome, and every paired difference (`actions`, `paired_differences`), including `kv-ladder` minus each fixed action and minus `mix-kv-ladder`.
2. The pass rule (`pattern_verdicts`).
3. Steady light, steady contended and transition segments for every entry, with paired differences (`phases`, `phase_differences`).
4. The per-phase hindsight reference and every entry minus it (`hindsight_per_phase`).
5. Secondary results, none of which can change the verdict: the tight target, correct answers per attributed GPU-second, background p95, preemptions and background jobs within target per cell, and what `kv-ladder` chose and why, by phase.
6. Mean power of every cell and the flag check. The interpretation also lists every repeated or discarded block.

## Commands

From `tcr_pipeline_full/tcr_pipeline/`, after the calibration and the first addendum:

```sh
python 15_matched_real_answers.py run \
  --plan /absolute/path/matched-real-answers-plan-150q-proportional-seed20261119/plan.json \
  --calibration /absolute/path/sustained-calibration-a6000-seed1042/calibration.json \
  --lengths tcr_results/main/lengths_v2.json --prompts /absolute/path/prompts.json \
  --hardware-json /absolute/path/hardware.json \
  --actions 1:0 4:0 1:2048 \
  --policies /absolute/path/hpml-final-project/docs/results/2026-11-22-controller-150q-three-seeds-4080/policy/policies.json \
  --patterns lc=light:300,contended:300 cl=contended:300,light:300 \
  --seeds 20261123 20261124 20261125 --target-fraction TF_FROM_ADDENDUM \
  --out /absolute/path/varying-load-a6000

python 15_matched_real_answers.py score \
  --out /absolute/path/varying-load-a6000 \
  --gold /absolute/path/matched-real-answers-plan-150q-proportional-seed20261119/gold.json
```

Expected length: six entries of about 1,300 to 1,600 s each per block, so roughly 2.5 h per block and 15 h in total, plus any repeated blocks.

## What this cannot establish

- Behaviour under other patterns: shorter phases, gradual ramps, or rates other than the frozen pair.
- Transfer of the thresholds to another model, cohort or latency target. On the A6000 the loose target comes from the A6000 calibration, while the thresholds were frozen on 4080 runs. That is part of what is tested, not something adjusted for.
- Any gain per GPU-second. On the 4080, `(1,0)` led on that measure at both constant rates.
- Variation between seeds beyond the three run. The intervals resample questions, not server runs.
