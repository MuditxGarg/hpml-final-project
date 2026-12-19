# HPML Final Project: LATTE, Load-Aware Test-Time Compute Routing for Shared LLM Serving

> **Course:** COMS 6998 High Performance Machine Learning, Columbia University
> **Semester:** Fall 2026
> **Instructor:** Dr. Kaoutar El Maghraoui

A reasoning model can spend extra compute on a question by thinking longer or by sampling several answers and voting. On a shared server, that extra work slows everyone else down. LATTE measures when it is worth it, and whether a controller that watches server load can choose better than one fixed setting.

- **The bottleneck is KV-cache memory.** When the cache fills, vLLM preempts requests and latency collapses, while GPU utilization reads 97 to 99% throughout.
- **Our controllers match the best fixed setting but do not beat it.** On the A100 under changing load, `kv-switch` got 535 of 750 timely correct answers and direct answering got 533.
- **More cache helped far more than routing.** Doubling the L40S KV cache raised overload goodput by 75.3%.

---

## Team Information

- **Team ID:** 24
- **Team Name (optional):** LATTE
- **Members:**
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

We optimize **inference**: Qwen3-1.7B answering math questions on a vLLM server that also carries background traffic. Each question gets an action `(N, B)`, where `N` is the number of sampled answers (width) and `B` is the thinking-token budget (depth). More of either can raise accuracy, but it also holds KV-cache memory for longer and delays other requests. We ask whether choosing `(N, B)` from live server load gives more correct answers before the deadline than any fixed action. The bottleneck is **memory capacity**, specifically the KV cache.

---

## 2. Model and Setup

- **Model:** Qwen3-1.7B in BF16, revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`. One transfer study uses Qwen3-8B.
- **Framework:** vLLM 0.32.0, PyTorch 2.13.0, Transformers 5.19.0, Python 3.12
- **Dataset:** [MATH-500](https://huggingface.co/datasets/HuggingFaceH4/MATH-500), the 500-problem `test` split (MIT License). The L40S capacity studies use other problems from the MATH test split, with MATH-500 excluded.
- **Changes from the upstream implementation:** none to vLLM or the model weights. The calibration, profiling, load generation and controllers are ours, in `tcr_pipeline_full/tcr_pipeline/` and `cluster/`.
- **Hardware:** RTX 4080 Laptop (12 GB), RTX A6000 (48 GB), L40S (48 GB), A100 SXM4 (40 GB) and L4. The laptop uses the CUDA 13.0 build of PyTorch and the other machines use CUDA 12.9. We never pool results across GPUs.
- **Server defaults:** 55,664-token KV cache, at most 128 running sequences, 5,120-token context, prefix caching on. The real-answer validation and deadline studies turn prefix caching off. The deadline study also uses FP16, 64 sequences and an 8,192-token context.

---

## 3. Baseline, Bottleneck and Optimizations

**Baseline.** We compare against three fixed actions under the same background traffic: direct answering `(1,0)`, four-sample voting `(4,0)` and long thinking `(1,2048)`. The table shows the share of questions answered correctly within 41.84 s on the RTX 4080 (three seeds, 450 jobs per entry).

| Load | `(1,0)` | `(4,0)` | `(1,2048)` |
| --- | --- | --- | --- |
| Light, 1.231 req/s | 0.700 | 0.742 | **0.767** |
| Contended, 2.463 req/s | **0.684** | 0.520 | 0.191 |

Source: [RTX 4080 controller study](docs/results/2026-11-22-controller-150q-three-seeds-4080/README.md). The width result depends on the machine state: in a [rerun of the same seeds at about 150 W](docs/results/2026-11-29-same-seed-contended-4080/), `(4,0)` scored 0.693, level with `(1,0)`. Depth collapsed in both.

**Bottleneck.** We sampled vLLM metrics and `nvidia-smi` once per second ([profiling pass](docs/results/2026-11-15-profiling-4080/README.md)).

- The first preemption and the first waiting request came within about 2 s of KV usage reaching 0.99, with only 72 to 90 of 128 sequence slots in use.
- The heaviest action, `(4,2048)`, raised background p95 latency from 26.9 to 84.9 s. Throughput stayed the same (2,606 vs. 2,604 tokens/s).
- Mean GPU utilization was 97 to 99% in every cell, healthy or not, so it says nothing about load.

To test the cause, we changed only the cache size on one GPU. Going from 55,664 to 40,000 tokens cut timely correct answers for `(4,0)` from 107 to 17 of 150, while `(1,0)` stayed at about 100 ([KV memory study](docs/results/2026-12-02-kv-saturation-4080/INTERPRETATION.md), one seed).

**Optimizations**

| Hypothesis | Optimization | Predicted effect | Measured effect |
| --- | --- | --- | --- |
| Using less compute as the cache fills avoids the collapse | `kv-ladder`: `(1,2048)` below 0.5 KV usage, `(4,0)` below 0.8, else `(1,0)` | Beat the best fixed action under changing load | Tied it at all eight GPU and load pairs ([four GPUs](docs/results/2026-11-30-cross-gpu/README.md)) and under changing load ([A6000](docs/results/2026-11-30-varying-load-a6000/INTERPRETATION.md)) |
| Width causes most preemptions | Remove `(4,0)` from the controller (A6000, three seeds) | Fewer preemptions, more correct answers per GPU-second | Preemptions fell from 1,822 to 896 and correct answers per GPU-second rose from 1.281 to 1.993. Direct answering was still better at 3.216 ([comparison](docs/results/2026-12-11-controller-comparison/Controller%20Comparison.md)) |
| A smoothed signal and only two actions reduce harm to other requests | `kv-switch`: `(1,2048)` while the 60 s mean KV usage is under a per-GPU threshold, else `(1,0)` | Match the best fixed action with less harm than `kv-ladder` | On the contended A100, background requests within the tight deadline rose from 0.169 to 0.459 and preemptions per cell fell from 2,115 to 340 ([A100 study](docs/results/2026-12-02-controller-v3-a100/INTERPRETATION.md)) |
| Knowing which questions are hard improves routing | `qkv-ladder`: adds a hidden-state difficulty probe | Beat random flagging | No clear gain: +0.027 [−0.016, +0.067] on the light A100 ([same study](docs/results/2026-12-02-controller-v3-a100/INTERPRETATION.md)) |
| KV capacity is the limit | Double the L40S cache to 111,328 tokens | No preemptions, higher goodput | Goodput +75.3% at 7.98 req/s and +49.0% at 7.50 req/s, with no preemptions ([cache sweep](docs/results/2026-12-03-cache-budget-load/README.md), [follow-up](docs/results/2026-12-03-capacity-followup/README.md)) |
| Shorter outputs hold less cache | Cut the output cap from 2,048 to 1,536 tokens (L40S, sustained queue) | Fewer tokens, higher throughput | Goodput +7.1% [+4.5, +10.3], accuracy +1.9 points [−0.8, +4.6] ([output caps](docs/results/2026-12-03-queued-midpoint/followup/README.md)) |

---

## 4. Results Summary

Square brackets hold 95% confidence intervals. "Timely correct" means graded correct and returned before the deadline.

**Larger KV cache: L40S, 7.98 background req/s, 2,048-token cap, 24.75 s deadline**

| Metric | Baseline (55,664 tokens) | Optimized (111,328 tokens) | Change |
| --- | --- | --- | --- |
| Goodput (timely deliveries/s) | 2.06 | 3.61 | **+75.3%** (53.6 to 121.1% over four panels) |
| Timely correct MATH answers | 111/192 | 129/192 | +9.4 points [+3.6, +15.1] |
| Eventually correct MATH answers | 129/192 | 131/192 | +1.0 points [−3.1, +5.2] |
| MATH answer latency (p50) | 18.6 s | 9.8 s | −8.8 s |
| Worst background p95 | 44.23 s | 28.76 s | −15.5 s |
| Background intervals meeting the deadline | 0/16 | 3/16 | +3 |
| Preemptions | 8,163 | 0 | −100% |
| Peak GPU memory | 11.97 GiB | 18.05 GiB | +6.08 GiB |
| GPU energy per timely delivery | 145.4 J | 83.2 J | −43% |

Source: [cache sweep](docs/results/2026-12-03-cache-budget-load/README.md). The p50 is computed from [`targets.csv`](docs/results/2026-12-03-cache-budget-load/targets.csv).

**Adaptive routing: A100, changing load, five seeds, 19.1 s deadline**

| Metric | Baseline `(1,0)` | Optimized `kv-switch` | Change |
| --- | --- | --- | --- |
| Timely correct answers | 533/750 | 535/750 | +0.27 points [−3.20, +3.47] |
| Timely correct at the tight 9.6 s deadline | 490/750 | 266/750 | −29.9 points |
| Timely correct per attributed GPU-second | 5.28 | 3.18 | −40% |
| Timely correct per whole GPU-second | 0.2229 | 0.2231 | +0.09% |

Sources: [A100 replay](docs/results/2026-12-02-a100-switching-load/README.md) and [whole-GPU analysis](docs/results/2026-12-16-whole-gpu/README.md). "Attributed" counts only the GPU time charged to the MATH requests.

Training time does not apply because this is an inference study. The model is the same before and after, so its size on disk does not change.

**Measurement method:** every entry in a block sees the same questions, arrival times, background traffic and decoding seeds. Controller studies use 150 questions per seed and a 60 s warm-up. They check that the server is idle between cells and flag GPU power differences above 10%. The L40S cache sweep uses four panels of 48 questions and a 45 s warm-up. Accuracy intervals come from a paired bootstrap over questions.

**Headline result:** doubling the KV cache raised L40S overload goodput by 75.3% with no measured accuracy loss, while no load-aware controller reliably beat the best fixed action.

Every study has its own folder in [`docs/results/`](docs/results/), and the [experiment log](docs/experiment-log.md) lists them by date.

---

## 5. Repository Structure

```
.
├── README.md
├── LICENSE
├── requirements.txt                  # GPU serving and benchmarking
├── requirements-cpu.txt              # quickstart and tests
├── configs/                          # server settings and frozen controller thresholds
├── scripts/                          # data download, server, baseline and optimized runs, quickstart
├── src/                              # pointer to the source folders below
├── tcr_pipeline_full/tcr_pipeline/   # calibration, profiling, harness, controllers, tests
├── cluster/                          # Slurm and cloud runs, capacity and deadline studies
├── demo/                             # offline replay and live demo
├── notebooks/                        # switching-load notebook
├── Pilot_Test/                       # first pilot, superseded
├── docs/                             # protocols, experiment log and results
└── deliverables/                     # report and presentation
```

The [pipeline README](tcr_pipeline_full/tcr_pipeline/README.md) describes each numbered script.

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

This needs only a CPU and takes about a minute. It covers the routing half of the headline: it recomputes the three-seed RTX 4080 controller comparison from the committed per-job records and checks all 100 paired differences and intervals against the committed table.

```bash
pip install -r requirements-cpu.txt
bash scripts/quickstart.sh
```

The L40S cache result needs the GPU. Its per-cell data are in [`docs/results/2026-12-03-cache-budget-load/`](docs/results/2026-12-03-cache-budget-load/).

To run the tests (CPU, a few minutes):

```bash
python -m pytest -q
```

**Checkpoints:** not needed. vLLM downloads the model from Hugging Face.

---

## 7. Experiment Tracking

- **Dashboard:** https://forge.coreweave.com/wandb/hpml-final-project-team24/latte (public)
- **Platform:** Weights & Biases, hosted on CoreWeave Forge
- **Run tags:** the project has 920 runs. Role tags are `baseline` (504), `optimized` (191) and `control` (153, background traffic only). Runs are also tagged by GPU, such as `rtx4080-laptop`, `a100` or `l40s`, and by study, such as `kv-saturation`, `cross-gpu` or `request-limit`.
- **Comparing baseline and optimized:** filter by a study tag, then group by the role tags.

There are no training curves because nothing is trained.

---

## 8. Correctness, Trade-offs and Observations

**Correctness check:** `math-verify` grades every answer against the MATH gold answer. Late, missing and failed answers count as wrong and stay in the denominator. An optimization passed on quality if the lower end of its 95% interval for timely accuracy was no worse than −5 points. Doubling the cache passed (+9.4 [+3.6, +15.1]), and so did the 1,536-token cap (+1.9 [−0.8, +4.6]). All 307 CPU tests pass.

**Observations:**

- **Larger cache:** it removed all preemptions because the same traffic no longer filled memory. Most of the gain went to background requests (1,517 of 1,535 extra timely deliveries). Even so, only 3 of 16 intervals met the background deadline at 7.98 req/s; at 7.50 req/s all 16 did.
- **Dropping width:** `kv-switch` gave 6.87 timely correct answers per GPU-second on the contended A100, against 3.44 for `kv-ladder`. It chose `(1,0)` for every contended job there, so the gain there came from answering directly, not from switching.
- **Why routing did not win:** there was little to gain. Picking the best action for each load phase in hindsight would have added 2.0 points in the A100 replay, 3.3 to 5.6 points in the later [request-limit study](docs/results/2026-12-16-request-limit-a100/INTERPRETATION.md), and at most 0.4 on the A6000. The 60 s average also reacted 8 to 22 s after load rose.
- **Trade-offs:** the larger cache costs 6.08 GiB of GPU memory. At light load, extra compute buys 6 to 8 accuracy points but uses at least twice the attributed GPU time of `(1,0)`.
- **What did not work:** `kv-switch` lost to the best fixed action on the contended A6000 (−0.042 [−0.076, −0.011]). [Pacing admissions](docs/results/2026-12-04-admission-pacing/README.md) only moved the queue outside vLLM. [Early stopping](docs/results/2026-12-16-prefix-stopping/README.md) saved at most 5.44% of thinking tokens within our quality limit.

![KV-cache usage, waiting requests and preemptions over time for (4,2048) on the contended RTX 4080](docs/results/2026-11-15-baseline-4080/figures/profile-collapse-timeline.png)

*Contended RTX 4080 running `(4,2048)`: once the cache fills, requests start to queue and preemptions climb.*

![Goodput and worst background p95 against load for both L40S cache sizes](docs/results/2026-12-03-cache-budget-load/operating-points.png)

*L40S goodput and worst background p95 as load rises. The larger cache (red) keeps gaining goodput after the smaller one (blue) collapses.*

---

## 9. AI Use Disclosure

**Did your team use any AI tool in this project?**

- [ ] No, we did not use any AI tool.
- [x] Yes, as described below.

| Tool | What we used it for | Files or sections affected | How we checked the result |
| --- | --- | --- | --- |
| Claude | Debugging and optimising harness scripts, environment setup, running small diagnostic checks, and formatting slide and report text for conciseness. | Source scripts, environment configs | Reviewed all generated code line by line, traced outputs against logged experiment metrics, and verified slide and report formatting edits kept our original technical content unchanged. |
| Claude Code | Automating launch, overnight monitoring, and preemption restarts for scheduled GPU jobs across WSL, Columbia Insomnia, and GCP. | Job runner scripts and cluster orchestration | Verified run configs and logs against our pre-specified experimental design; every follow-up experiment was chosen from our own analysis of prior results. |
| Gemini | Copyediting, tightening prose, and adjusting LaTeX layout, TikZ/PGFPlots figures, and table formatting on our drafted report. | Final report (`.tex`) | Checked every edit against our draft and raw result tables to ensure no numbers, interpretations, or conclusions were altered. |
| Gemini, ChatGPT / Codex, Claude / Claude Code | Used as a technical sounding board after team brainstorming: we shared our own hypotheses and results to solicit critiques, surface edge cases, and compare feedback across tools. | Experimental planning and ablation design | Evaluated all suggestions critically as a group against our repository code and data; only ideas we independently validated were adopted, and all final implementations and analyses were our own. |

By submitting, the team confirms that we designed all experiments, performed all profiling analyses, and produced all interpretations and conclusions, and that we disclosed all AI assistance above.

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

---

## 11. Course Project Bonus

**Blog post:** [98% Busy and Falling Over: The Bottleneck Your GPU Graph Can't See](https://muditgarg.in/blog/gpu-busy-server-falling-over), by Mudit Garg, published December 18, 2026. It explains why GPU utilization hid the latency collapse in our profiling runs, and which vLLM metrics to watch instead.
