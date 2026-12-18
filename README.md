# HPML Final Project: LATTE, Load-Aware Test-Time Compute Routing for LLM Serving

> **Course:** COMS 6998 High Performance Machine Learning, Columbia University
> **Semester:** Fall 2026
> **Instructor:** Dr. Kaoutar El Maghraoui

---

**No tested controller has established a repeatable throughput advantage over the best fixed action under changing load.** In nine repeated comparisons using whole GPU time, two adaptive point estimates were positive. Both changed sign across serving seeds. Combining separately reset light and busy runs gave a larger gain, but a simple per-load choice captured nearly all of it on the A100. [Whole-device measurements](docs/results/2026-12-16-whole-gpu/README.md) · [Deadline and action checks](docs/results/2026-12-16-deadline-sensitivity/README.md)

In the five-seed A100 light-to-contended replay, `kv-switch` delivered 535/750 timely correct answers and the best fixed action delivered 533/750. The paired difference was +0.27 percentage points (95% CI −3.20 to +3.47). [Recovered A100 measurements](docs/results/2026-12-02-a100-switching-load/README.md)

On 6,400 archived thinking paths, allowing a single intermediate answer to trigger a stop saved at most 5.44% of thinking tokens among the learned rules that met the quality margin. A prompt-based direct-or-full rule and a direct-first restart rule each saved about 30% of total generation. Both missed the margin. On 100 separate confirmation questions, the registered draft-based policy saved 30.73% of thinking tokens. Paying for the draft increased total generation by 14.35%. Its live comparison is pending. [Early exits](docs/results/2026-12-16-prefix-stopping/README.md) · [Prompt allocation](docs/results/2026-12-16-allocation/README.md) · [Restarts](docs/results/2026-12-16-direct-first/README.md)

## Team Information

- **Team ID:** 24
- **Team Name (optional):** LATTE
- **Members:** *(UNIs from the Team 24 revised project proposal; role summaries reflect committed work on `main`)*
  - Mudit Garg (mg5050, GitHub: [@MuditxGarg](https://github.com/MuditxGarg)): sustained calibration, profiling pass, matched real-answer harness, `kv-ladder`/`kv-switch`/`qkv-ladder` controllers, KV-saturation study, cross-GPU replication, W&B logging, demo, and submission layout
  - Peiyan Sun (ps3558, GitHub: [@Spi1er](https://github.com/Spi1er)): matched serving interference & real-answer validation, PR reviews, controller work-quality analysis, deadline-adaptation studies, and demo walkthrough
  - Wei Ye Tan (wt2358, GitHub: [@Twy343](https://github.com/Twy343)): A6000 controller/cap ablations, L40S cache/budget/burst capacity and admission-pacing experiments, replica validation, and offline stopping/routing analyses
  - Yussef Ali (ya2609, GitHub: [@YussefA](https://github.com/YussefA)): LATTE E2 notebook (`notebooks/LATTE_E2_v2.ipynb`), pre-registered RTX A6000 switching-load controller run and switching-load runner support, and cross-study controller comparison

### Contribution Statements

- **Mudit Garg:** I built the core pipeline: the 500-question accuracy labels, the profiling pass, the sustained calibration and the matched real-answer harness that compares fixed actions and per-request policies on identical traffic. I designed the load-aware controllers (`kv-ladder` with frozen thresholds, then `kv-switch`) and ran the RTX 4080 baseline, load-ladder, controller and time-varying studies, then replicated them on the A6000, A100 and L4 and ran the KV-saturation test that isolated the cause of the width collapse. I also built the KV fluid model, the cluster and cloud job tooling, the live and replay demos, the experiment tracking and the A100 request-limit study. I led the Baseline, Measure, Find the bottleneck and Hypothesis steps.
- **Peiyan Sun:** I rebuilt the offline evaluation using nested cross-validation on 500 MATH-500 questions. I ran matched T4 interference tests and set up the offline cluster environment for real-answer validation under light and heavy load. I analyzed recorded runs to estimate how much output the queue-aware controller could save and measured the associated quality trade-offs. I also corrected the same-action diagnostics. On an RTX A6000, I designed and ran a study comparing advance knowledge of load with a real-time scheduling rule, matched random allocation and fixed policies. I led the remeasurement, quality checks and interpretation for this study and extended the existing replay demo to compare recorded loads offline.
- **Wei Ye Tan:** I led the serving optimization and remeasurement experiments. I extended the team's vLLM harness with Slurm runners, replay of recorded arrivals, queue-aware output limits and admission pacing. I wrote independent checks to reconstruct deadline results from request timestamps. On the RTX A6000, I ran a changing-load pilot, tested early final answers and measured the effect of removing four-sample voting across three seeds. On the L40S, I varied the output cap and KV cache size. Doubling the cache raised goodput by 75.3% at overload, yet only 3 of 16 intervals met the background deadline. I replayed BurstGPT arrivals with and without MATH requests to isolate the source of delays. I also reconstructed the team's A100 results, reanalyzed 17 archived series using whole-GPU time, tested offline routing and stopping rules, and audited the first comparison of one and two replicas.
- **Yussef Ali:** I designed, pre-registered and ran the switching-load controller study on the RTX A6000, adding time-varying load support to our matched serving harness. Across six blocks (450 target jobs per entry and pattern), the frozen `kv-ladder` controller tied the best fixed action, and a per-phase hindsight reference showed at most 0.4 points of headroom for any switching policy. This showed that on the A6000 the limit was the set of available actions, not the controller's decisions: one fixed action (four parallel samples) already handled both load phases. Together with the other GPUs, where the controller also tied but never beat the best fixed action, this supports the project's main finding that load-aware routing tracks the best fixed action but never beats it on this workload.

## Submission Links

| Item | Link |
| --- | --- |
| GitHub repository | https://github.com/MuditxGarg/hpml-final-project |
| Experiment-tracking dashboard (public) | https://forge.coreweave.com/wandb/hpml-final-project-team24/latte |
| Final report | [`deliverables/Team24_HPML_Final_Report.pdf`](deliverables/) |
| Final presentation | [`deliverables/Team24_HPML_Final_Presentation.pptx`](deliverables/) |

The report and presentation in `deliverables/` are the same files uploaded to CourseWorks.

---

## 1. Problem Statement

This project studies **inference** serving for reasoning LLMs (Qwen3-1.7B on MATH-500 served with vLLM), where spending more test-time compute—either more parallel samples (width `N`) or longer thinking (depth `B`)—improves accuracy but also increases latency and slows down co-running background traffic. We measure whether choosing `(N, B)` adaptively from live server load beats fixed actions on timely correct answers and correct answers per GPU-second at a p95 latency target. The primary bottleneck we address is **KV-cache memory capacity** and the resulting preemption/queueing collapse under contention.

---

## 2. Model and Setup

- **Model:** Qwen3-1.7B, revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`, BF16. A separate transfer study uses Qwen3-8B.
- **Framework:** vLLM 0.32.0, PyTorch 2.13.0, Transformers 5.19.0, Python 3.12
- **Dataset:** [MATH-500](https://huggingface.co/datasets/HuggingFaceH4/MATH-500), 500 competition mathematics problems (`test` split). License: MIT (per the Hugging Face dataset card).
- **Changes from the upstream implementation:** No modifications to the upstream vLLM engine or Qwen3 model weights. Custom calibration, profiling, matched real-answer harness, and per-job KV-usage policies live in `tcr_pipeline_full/tcr_pipeline/` and `cluster/`. Note: prefix caching varied by study (`--enable-prefix-caching` in the calibrated KV controller, cross-GPU, and RTX A6000 switching-load scripts; `--no-enable-prefix-caching` in the real-answer validation and deadline-adaptation scripts).
- **Hardware:** RTX 4080 Laptop (12 GB, CUDA 13.0 build of PyTorch 2.13.0), RTX A6000 (48 GB), A100 SXM4 40 GB, L4, and L40S (cloud runs use CUDA 12.9 builds of PyTorch 2.13.0 and vLLM 0.32.0). Results from different machines are never pooled.

---

## 3. Baseline, Bottleneck and Optimizations

- **Baseline:** Fixed actions `(1,0)` (direct answer), `(4,0)` (4 parallel direct samples), and `(1,2048)` (single 2,048-token thinking sample) evaluated with matched synthetic background traffic. On the RTX 4080 three-seed 150-question cohort (loose target 41.84 s, 450 jobs per entry), `(1,0)` achieved 0.700 light / 0.684 contended correct within loose (2.2970 contended per attributed GPU-s); `(4,0)` achieved 0.742 / 0.520; `(1,2048)` achieved 0.767 / 0.191 ([RTX 4080 report](docs/results/2026-11-22-controller-150q-three-seeds-4080/README.md)).
- **Bottleneck:** **Memory capacity (KV cache)** triggering preemptions and queueing—not sequence-slot saturation or compute utilization. In the RTX 4080 profiling pass (`55,664`-token KV cache, `--max-num-seqs 128`), the first preemption and waiting request appeared within ~2 s of KV-cache usage reaching 0.99 at only 72–90 running sequences, causing 9–25 s request stalls while mean GPU utilization stayed 97–99% in every cell (including the light control). Collapsed `(4,2048)` at the contended rate delivered 2,606 tokens/s—virtually identical to the control (2,604 tokens/s) and below `(4,0)` (2,776 tokens/s) ([profiling pass](docs/results/2026-11-15-profiling-4080/README.md)). A single-variable RTX 4080 Arm A sweep confirmed causality: shrinking the KV cache from 55,664 to 40,000 tokens flipped `(1,0) − (4,0)` from `−0.047 [−0.113, +0.020]` to `+0.560 [+0.480, +0.640]` ([KV memory study](docs/results/2026-12-02-kv-saturation-4080/INTERPRETATION.md)).

| Hypothesis | Optimization | Predicted effect | Measured effect |
| --- | --- | --- | --- |
| Stepping down compute as KV-cache occupancy rises avoids preemption collapse under contention | `kv-ladder`: `(1,2048)` if KV < 0.5, `(4,0)` if < 0.8, else `(1,0)` | *Not pre-specified numerically* | RTX 4080 (3 seeds): 0.756 light / 0.693 contended correct within loose (ties best fixed at both rates; +0.384 vs load-blind mixture under contention). Under contention, causes 352–2,552 preemptions vs 0–310 for `(1,0)` ([report](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md)). |
| Dropping width `(4,0)` and switching on a calibration-derived 60 s mean KV limit (0.4838 on A100) cuts preemptions and background harm | `kv-switch` (v3): `(1,2048)` while 60 s mean KV < threshold, else `(1,0)` | Track best fixed action with less harm and lower cost than `kv-ladder` | A100 constant load (3 seeds): 0.796 light / 0.700 contended; contended bg within tight 0.459 vs 0.169 for `kv-ladder`; 6.8668 vs 3.4353 correct/GPU-s; 340 vs 2,115 preemptions/cell ([report](docs/results/2026-12-02-controller-v3-a100/INTERPRETATION.md)). A100 switching load (5 seeds): 535/750 vs 533/750 for `(1,0)` (+0.27 pp, 95% CI −3.20 to +3.47) ([report](docs/results/2026-12-02-a100-switching-load/README.md)). |
| Removing width `(4,0)` from the A6000 controller reduces KV-induced preemptions | Two-action controller (depth vs direct) | Fewer preemptions than three-action controller | A6000 1-seed ablation: preemptions 48 → 0, +0.540 [+0.249, +0.841] correct/GPU-s vs original; 3-seed absolute ladder: 1,822 → 896 preemptions, +0.712 [+0.488, +0.945], still below `(1,0)` (1.993 vs 3.216) ([comparison](docs/results/2026-12-11-controller-comparison/Controller%20Comparison.md)). |
| Conditioning the ladder on a per-question probe gain estimate beats random flagging | `qkv-ladder` (v2) vs `qkv-ladder-random` | Outperform `qkv-ladder` and random flagging | Failed: on A100 (3 seeds), light `qkv-ladder` − `qkv-ladder-random` = +0.027 [−0.016, +0.067]; contended − `kv-ladder` per GPU-s = +0.285 [−0.104, +0.767] ([report](docs/results/2026-12-02-controller-v3-a100/INTERPRETATION.md)). |
| Increasing KV-cache size raises capacity under sustained queueing | L40S KV-cache sweep | Higher timely throughput under load | At 7.98 req/s peak (2,048-token cap), doubling cache raised timely deliveries 2.06 → 3.61/s; at 7.50 req/s, +49.0% timely throughput ([cache sweep](docs/results/2026-12-03-cache-budget-load/README.md), [follow-up](docs/results/2026-12-03-capacity-followup/README.md)). |

Evidence: [profiling pass](docs/results/2026-11-15-profiling-4080/README.md), [sustained calibration](docs/results/2026-11-15-sustained-calibration-4080/), [KV memory study](docs/results/2026-12-02-kv-saturation-4080/INTERPRETATION.md), [request limit study](docs/results/2026-12-16-request-limit-a100/INTERPRETATION.md).

---

## 4. Results Summary

*Machines are never pooled. Below are the headline matched comparisons from the RTX 4080 and A100 runs; training time per epoch is N/A (inference study), and model checkpoint size on disk is not recorded in these summary tables.*

### RTX 4080 Laptop (12 GB) — 3 seeds, 150 questions (450 jobs/entry, loose target 41.84 s)

| Metric (contended, 2.463 req/s) | Fixed `(1,0)` baseline | `kv-ladder` | Change (`kv-ladder` − `(1,0)`) | Source |
| --- | --- | --- | --- | --- |
| Correct within loose (41.84 s) | 0.684 [0.624, 0.749] | 0.693 [0.629, 0.758] | +0.009 [−0.027, +0.042] | [`docs/results/2026-11-22-controller-150q-three-seeds-4080/README.md`](docs/results/2026-11-22-controller-150q-three-seeds-4080/README.md) |
| Correct within loose / attributed GPU-s | 2.2970 [1.8504, 2.7908] | 0.9082 [0.7392, 1.1260] | −1.389 [−1.696, −1.115] | [`INTERPRETATION.md`](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md) |
| Preemptions (seeds 16 / 17 / 18) | 310 / 38 / 0 | 2,552 / 846 / 352 | higher in 3/3 seeds | [`INTERPRETATION.md`](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md) |
| Peak KV cache usage (fixed allocation) | 1.00 | 1.00 | fixed 55,664 tokens | [`README.md`](docs/results/2026-11-22-controller-150q-three-seeds-4080/README.md) |
| Latency (p50) | *Not reported in summary table* | *Not reported in summary table* | — | — |
| Training time per epoch | N/A (inference) | N/A (inference) | — | — |

At the **light** rate (1.231 req/s), `kv-ladder` scored 0.756 vs 0.700 for `(1,0)` (+0.056 [+0.009, +0.104]) and 0.767 for `(1,2048)` (−0.011 [−0.042, +0.020]).

### A100 SXM4 40 GB — `kv-switch` vs `kv-ladder` and `(1,0)` (constant load, 3 seeds, 450 jobs/entry)

| Metric (contended, 7.318 req/s) | Fixed `(1,0)` | `kv-ladder` | `kv-switch` | Source |
| --- | --- | --- | --- | --- |
| Correct within loose | 0.718 [0.658, 0.778] | 0.693 [0.629, 0.760] | 0.700 [0.636, 0.760] | [`docs/results/2026-12-02-controller-v3-a100/README.md`](docs/results/2026-12-02-controller-v3-a100/README.md) |
| Correct within loose / attributed GPU-s | 7.0955 [5.7529, 8.5311] | 3.4353 [2.7756, 4.3646] | 6.8668 [5.6802, 8.3156] | [`README.md`](docs/results/2026-12-02-controller-v3-a100/README.md) |
| Background within tight target | 0.473 | 0.169 | 0.459 | [`README.md`](docs/results/2026-12-02-controller-v3-a100/README.md) |
| Mean preemptions per cell | 317 | 2,115 | 340 | [`README.md`](docs/results/2026-12-02-controller-v3-a100/README.md) |

### A100 SXM4 40 GB — 5-seed light-to-contended replay (750 jobs/entry, 19.1456 s target)

| Action | Timely correct / 750 | `kv-switch` − action (pp, 95% CI) | Timely correct / attributed GPU-s | Source |
| --- | --- | --- | --- | --- |
| Fixed `(1,0)` | 533 | +0.27 (−3.20, +3.47) | 5.28 | [`docs/results/2026-12-02-a100-switching-load/README.md`](docs/results/2026-12-02-a100-switching-load/README.md) |
| `kv-switch` | 535 | — | 3.18 | [`README.md`](docs/results/2026-12-02-a100-switching-load/README.md) |
| `kv-ladder` | 537 | — | 2.43 | [`README.md`](docs/results/2026-12-02-a100-switching-load/README.md) |

**Measurement method:** 3 serving seeds per constant-load study (5 seeds for the A100 switching-load replay; 3 seeds for the RTX A6000 switching-load study), 150 MATH-500 questions per block, matched background trace and target schedule across all entries in a block, 60 s warm-up prior to the measured window (profiling pass and A100 replay), idle checks before/after each cell, GPU power checks (10% rule), and 2,000-resample paired percentile bootstrap over questions (keeping seeds of a question together) for 95% confidence intervals.

**Headline result (one sentence):** No tested load-adaptive controller established a repeatable throughput or timely-correctness advantage over the best fixed action under changing load, though dropping width (`kv-switch`) matched `kv-ladder`'s accuracy at constant load on the A100 while doubling timely correct answers per GPU-second (6.87 vs 3.44) and cutting mean preemptions from 2,115 to 340 per cell.

Result folders: [constant load on four GPUs](docs/results/2026-11-30-cross-gpu/README.md), [RTX A6000 switching load](docs/results/2026-11-30-varying-load-a6000/INTERPRETATION.md), [`kv-switch` on the A100](docs/results/2026-12-02-controller-v3-a100/README.md), [deadline study](docs/results/2026-12-13-deadline-adaptation/README.md), [all folders](docs/results/), [dated notes](docs/experiment-log.md).

---

## 5. Repository Structure

```
.
├── README.md
├── LICENSE
├── requirements.txt          # GPU serving and benchmarking
├── requirements-cpu.txt      # quickstart and tests
├── configs/                  # shared settings and frozen policies
├── scripts/                  # quickstart, data download, server, baseline and optimized runs
├── src/                      # pointer to the source tree
├── tcr_pipeline_full/tcr_pipeline/   # pipeline and tests
├── cluster/                  # Slurm and cloud launchers
├── demo/                     # replay and live demo
├── docs/                     # protocols and dated result folders
└── deliverables/             # report and presentation
```

---

## 6. How to Reproduce

### 6.1 Environment

```bash
git clone https://github.com/MuditxGarg/hpml-final-project.git
cd hpml-final-project
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # GPU machine; use requirements-cpu.txt for the quickstart only
```

**Requirements:** Linux, Python 3.12, CUDA 12.9 or newer, GPU with at least 12 GB.

### 6.2 Data

```bash
bash scripts/download_dataset.sh
```

Downloads MATH-500 and the tokenizer, then writes the prompt file, the 150-question cohort and the answer key to `data/`. The script reports whether the prompt file is identical to the one used for the reported runs.

### 6.3 Baseline and Optimized Runs

Describe the machine in `data/hardware.json` (copy `configs/hardware.example.json`), then start the server in one shell:

```bash
bash scripts/start_server.sh
```

and run in another:

```bash
bash scripts/run_baseline.sh       # fixed actions; calibrates the background load first
bash scripts/run_optimized.sh      # per-request selection, same questions and seeds
```

Each comparison takes hours on one GPU. The `kv-switch` threshold in `configs/` belongs to the A100; see [configs/README.md](configs/README.md) before using another GPU.

### 6.4 Evaluation

Both run scripts grade the answers and write `summary.json` and `scored.jsonl` to `results/<run>/`. To compare the two:

```bash
python tcr_pipeline_full/tcr_pipeline/15_matched_real_answers.py compare --runs results/baseline results/optimized --output results/comparison.json
```

### 6.5 Profiling

With the server running and a calibration in `results/calibration/`, see [docs/profiling-pass.md](docs/profiling-pass.md) for `14_profiling_pass.py`, which records running and waiting requests, KV cache use, preemptions, time to first token and GPU power.

### 6.6 Quickstart: Headline Result

CPU only, about a minute. It recomputes the three-seed RTX 4080 controller comparison (150 questions) from the committed per-job records and checks every paired difference and interval against the committed table:

```bash
pip install -r requirements-cpu.txt
bash scripts/quickstart.sh
```

Tests, also CPU only:

```bash
python -m pytest -q
```

**Checkpoints:** not needed; the model is downloaded from Hugging Face.

---

## 7. Experiment Tracking

- **Dashboard:** https://forge.coreweave.com/wandb/hpml-final-project-team24/latte
- **Platform:** Weights & Biases
- **Run tags:** Verified across **920 live W&B runs** (919 `finished`, 1 `crashed`) via the public W&B API (`api.wandb.ai/graphql`):
  - Role tags: `baseline` (504), `optimized` (191), `control` (153)
  - Hardware tags: `rtx4080-laptop` (474), `a6000` (103), `rtx-a6000-insomnia` (92), `a100` (87), `a100-gcp` (50), `l4` (49), `gcp-a100-40gb` (26), `gcp-l4` (20), `l40s` (10), `rtx-a6000` (7)
  - Study tags: `controller-v3` (218), `cross-gpu` (152), `issue-15` (92), `time-varying` (88), `request-limit` (50), `kv-saturation` (49), `qwen3-8b` (46), `issue-11` (37), `issue-8` (24), `power-state` (24), `report-backfill` (19), `issue-11-follow-up` (19), `offline` (2)
- **Report or saved view:** No separate saved W&B Report view; all 920 runs and comparisons are publicly accessible and filterable by the `baseline`, `optimized`, `control`, hardware, and study tags on the project dashboard above.

This is an inference study, so there are no training curves.

---

## 8. Correctness, Trade-offs and Observations

**Correctness or quality check:** Every matched real-answer cell grades generated MATH-500 responses against the gold answers using exact boxed-answer verification (`math-verify` / project verifier); missing answers, timeouts, and failures remain in every denominator (nothing is dropped). The CPU quickstart (`bash scripts/quickstart.sh`) recomputes the three-seed RTX 4080 controller comparison from committed per-job records and checks every paired difference and interval against the committed table. All 301 CPU unit tests pass for the December 16 studies ([`docs/results/2026-12-16-vote-cancellation/cpu-tests.xml`](docs/results/2026-12-16-vote-cancellation/cpu-tests.xml)).

**Observations:**

- **KV-cache exhaustion drives collapse, not compute or sequence slots:** On the RTX 4080 profiling pass, GPU utilization stayed 97–99% across both healthy and collapsed cells while preemptions began within ~2 s of KV-cache usage hitting 0.99 (at 72–90 running sequences, well under `--max-num-seqs 128`). Shrinking the cache from 55,664 to 40,000 tokens flipped `(1,0) − (4,0)` from `−0.047` to `+0.560`.
- **Removing width cuts interference (`kv-switch` vs `kv-ladder`):** On the A100 constant-load run, dropping `(4,0)` kept contended background requests within the tight target at 0.459 (vs 0.169 for `kv-ladder`), cut mean preemptions per cell from 2,115 to 340, and doubled timely correct answers per GPU-second (6.87 vs 3.44).
- **Load awareness beats load-blind mixtures, but does not beat the best fixed action:** Under contention, `kv-ladder` beat its load-blind mixture on every tested GPU (+0.133 on 4080, +0.167 on A6000, +0.497 on A100, +0.390 on L4), yet in nine repeated changing-load comparisons using whole GPU time, no tested controller achieved a repeatable gain over the best fixed action.
- **Trade-offs:** Extra compute (depth or width) raised raw accuracy by ~6–8 points over `(1,0)` in the RTX 4080 150-question cohort, but cost GPU-seconds, increased preemptions, and harmed co-running background requests once the KV cache filled.
- **What did not work:** (1) Question-aware `qkv-ladder` (v2) did not beat random flagging on A100 (+0.027 [−0.016, +0.067] at light load). (2) Under changing load on the RTX A6000 (`cl` and `lc`), `kv-ladder` tied `(4,0)` (−0.009 and −0.011; intervals include zero) because per-phase hindsight itself had almost no room (+0.000 and +0.004). (3) On A100 switching load, `kv-switch`'s 60 s trailing KV mean lagged 8–22 s after load rose and finished at +0.27 pp [−3.20, +3.47] vs `(1,0)`.

![RTX 4080 profiling collapse timeline](docs/results/2026-11-15-baseline-4080/figures/profile-collapse-timeline.png)

![A100 matched actions comparison for kv-switch, kv-ladder, and fixed actions](docs/results/2026-12-02-controller-v3-a100/figures/matched-actions.png)

---

## 9. AI Use Disclosure

*Copied from `HPML Final Report.pdf`. Per the HPML AI Use Policy on CourseWorks, the same block goes in the appendix of the final report.*

**Did your team use any AI tool in this project?**

- [ ] No, we did not use any AI tool.
- [x] Yes, as described below.

| Tool | What we used it for | Files or sections affected | How we checked the result |
| --- | --- | --- | --- |
| Claude | Code generation, summarizing teammates' code, setting up environments, help with slide formatting | Most sections and files | Reading the outputs thoroughly and tracing back outputs to results or experiments to investigate any bugs, important metrics, etc. |

By submitting, the team confirms that the analysis, interpretations, and conclusions are our own and that all AI assistance is disclosed above.

---

## 10. License and Citation

Released under the [MIT License](LICENSE). See [`LICENSE`](LICENSE).

```bibtex
@misc{team242026hpml,
  title  = {LATTE: Load-Aware Test-Time Compute Routing for LLM Serving},
  author = {Garg, Mudit and Sun, Peiyan and Tan, Wei Ye and Ali, Yussef},
  year   = {2026},
  note   = {HPML Fall 2026 Final Project, Columbia University},
  url    = {https://github.com/MuditxGarg/hpml-final-project}
}
```

**Contact:** open a GitHub Issue at https://github.com/MuditxGarg/hpml-final-project/issues.

For the full chronological experiment log (reports 1–48), December 16 test summary, and next decisions, see [docs/experiment-log.md](docs/experiment-log.md). File-level pipeline details are in [tcr_pipeline_full/tcr_pipeline/README.md](tcr_pipeline_full/tcr_pipeline/README.md).
