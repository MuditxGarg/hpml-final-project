# HPML Final Project: [Project Title]

> **Course:** COMS 6998 High Performance Machine Learning, Columbia University
> **Semester:** Fall 2026
> **Instructor:** Dr. Kaoutar El Maghraoui

---

## Team Information

- **Team ID:** 24
- **Members:**
  - Mudit Garg ([UNI], GitHub: [@MuditxGarg](https://github.com/MuditxGarg)): [main contribution]
  - Peiyan Sun (ps3558, GitHub: [@Spi1er](https://github.com/Spi1er)): [main contribution]
  - Wei Ye Tan (wt2358, GitHub: [@Twy343](https://github.com/Twy343)): [main contribution]
  - Yussef Ali ([UNI], GitHub: [@YussefA](https://github.com/YussefA)): [main contribution]

### Contribution Statements

- **Mudit Garg:** [statement]
- **Peiyan Sun:** [statement]
- **Wei Ye Tan:** [statement]
- **Yussef Ali:** [statement]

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

[2 to 4 sentences: the workload and system, why it matters, inference, and the bottleneck targeted.]

---

## 2. Model and Setup

- **Model:** Qwen3-1.7B, revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`, BF16. A separate transfer study uses Qwen3-8B.
- **Framework:** vLLM 0.32.0, PyTorch 2.13.0, Transformers 5.19.0, Python 3.12
- **Dataset:** [MATH-500](https://huggingface.co/datasets/HuggingFaceH4/MATH-500), 500 competition mathematics problems (`test` split). License: [check the dataset card]
- **Changes from the upstream implementation:** [what was modified, or "none"]
- **Hardware:** RTX 4080 Laptop (12 GB), RTX A6000, A100 SXM4 40 GB, L4 and L40S. Results from different machines are never pooled.

---

## 3. Baseline, Bottleneck and Optimizations

- **Baseline:** [configuration and the measured starting number]
- **Bottleneck:** [which resource, and the profiler evidence]

| Hypothesis | Optimization | Predicted effect | Measured effect |
| --- | --- | --- | --- |
| [why it should help] | [what changed] | [expected number] | [measured] |

Evidence: [profiling pass](docs/results/2026-11-15-profiling-4080/README.md), [sustained calibration](docs/results/2026-11-15-sustained-calibration-4080/), [KV memory study](docs/results/2026-12-02-kv-saturation-4080/README.md), [request limit study](docs/results/2026-12-16-request-limit-a100/README.md).

---

## 4. Results Summary

| Metric | Baseline | Optimized | Change | Source (run or file) |
| --- | --- | --- | --- | --- |
| Task metric (correct answers) | | | | |
| Latency | | | | |
| Throughput | | | | |
| Peak GPU memory | | | | |

**Measurement method:** [number of runs, warm-up, how timings were taken]

**Headline result (one sentence):** [sentence]

Result folders: [constant load on four GPUs](docs/results/2026-11-30-cross-gpu/README.md), [`kv-switch` on the A100](docs/results/2026-12-02-controller-v3-a100/README.md), [deadline study](docs/results/2026-12-13-deadline-adaptation/README.md), [all folders](docs/results/), [dated notes](docs/experiment-log.md).

---

## 5. Repository Structure

```
.
├── README.md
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

### 6.6 Quickstart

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
- **Run tags:** by machine and study. [Baseline and optimized tags, once added.]
- **Report or saved view:** [link]

This is an inference study, so there are no training curves.

---

## 8. Correctness, Trade-offs and Observations

**Correctness or quality check:** [what was compared, on which inputs, the tolerance and the result]

**Observations:**

- **[Optimization]:** [effect and reason]
- **Trade-offs:** [costs]
- **What did not work:** [what and why]

---

## 9. AI Use Disclosure

**Did your team use any AI tool in this project?**

- [ ] No, we did not use any AI tool.
- [ ] Yes, as described below.

| Tool | What we used it for | Files or sections affected | How we checked the result |
| --- | --- | --- | --- |
| [tool] | [use] | [files] | [check] |

By submitting, the team confirms that the analysis, interpretations, and conclusions are our own and that all AI assistance is disclosed above.

---

## 10. License and Citation

Released under the [license] License. See [`LICENSE`](LICENSE).

```bibtex
@misc{team242026hpml,
  title  = {[Project Title]},
  author = {Garg, Mudit and Sun, Peiyan and Tan, Wei Ye and Ali, Yussef},
  year   = {2026},
  note   = {HPML Fall 2026 Final Project, Columbia University},
  url    = {https://github.com/MuditxGarg/hpml-final-project}
}
```

**Contact:** open a GitHub Issue.
