# HPML Final Project: [Project Title]

> **Course:** COMS 6998 High Performance Machine Learning, Columbia University
> **Semester:** Fall 2026
> **Instructor:** Dr. Kaoutar El Maghraoui

---

**No tested controller has established a repeatable throughput advantage over the best fixed action under changing load.** In nine repeated comparisons using whole GPU time, two adaptive point estimates were positive. Both changed sign across serving seeds. Combining separately reset light and busy runs gave a larger gain, but a simple per-load choice captured nearly all of it on the A100. [Whole-device measurements](docs/results/2026-12-16-whole-gpu/README.md) · [Deadline and action checks](docs/results/2026-12-16-deadline-sensitivity/README.md)

In the five-seed A100 light-to-contended replay, `kv-switch` delivered 535/750 timely correct answers and the best fixed action delivered 533/750. The paired difference was +0.27 percentage points (95% CI −3.20 to +3.47). [Recovered A100 measurements](docs/results/2026-12-02-a100-switching-load/README.md)

On 6,400 archived thinking paths, allowing a single intermediate answer to trigger a stop saved at most 5.44% of thinking tokens among the learned rules that met the quality margin. A prompt-based direct-or-full rule and a direct-first restart rule each saved about 30% of total generation. Both missed the margin. On 100 separate confirmation questions, the registered draft-based policy saved 30.73% of thinking tokens. Paying for the draft increased total generation by 14.35%. Its live comparison is pending. [Early exits](docs/results/2026-12-16-prefix-stopping/README.md) · [Prompt allocation](docs/results/2026-12-16-allocation/README.md) · [Restarts](docs/results/2026-12-16-direct-first/README.md)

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

Details and the file list are in `tcr_pipeline_full/tcr_pipeline/README.md`.

The published request timestamps let you recalculate the L40S background p95s on CPU. The December 9 burst study passed its 225 CPU tests with Python 3.12.16. [Recalculate the capacity results](docs/cluster-dynamic-load.md#check-the-published-capacity-results) · [Check the two latest burst studies](docs/cluster-dynamic-load.md#check-the-burst-margin-and-interference-results) · [CPU environment](docs/evaluation.md) · [Test results](docs/results/2026-12-09-burst-interference/cpu-tests.xml)

For the December 16 studies, [all 301 CPU tests passed](docs/results/2026-12-16-vote-cancellation/cpu-tests.xml). Each report includes its input sources and CPU checks. The learned stopping model has a [separate refit check](docs/results/2026-12-16-prefix-stopping/README.md#refit-sensitivity) for differences between numerical libraries.

## Next decisions

1. In the [first L40S replica pair](docs/results/2026-12-16-replica-interim/README.md), two devices passed 12/12 intervals. The reversed-order run must bring that to 24/24. Both pooled accuracy differences need lower 95% bounds of at least −5 points before opening the four reserved windows. [Registered validation](docs/results/2026-12-12-replica-validation/design.md)
2. For the frozen stopping study, retain the 87-second target and compare adaptive throughput against all 25 fixed actions and four load-blind controls. Check whether pressure actually changes decisions. [Registered test and block sensitivity](docs/results/2026-12-16-pressure-resolution/README.md)
3. Use burst forecasts to select stress cases. A schedule that looks safe still needs measurement. A 50-second mean missed every transfer failure in the [arrival-only study](docs/results/2026-12-16-burst-preflight/README.md).

The original direct-cap correction and prompt probe have [reproduction instructions](docs/evaluation.md). The 400 development questions have now supported multiple exploratory analyses. Future claims about a new simulator or allocation policy need fresh evaluation data.

## Latest experiment reports

Read these in order; each report includes raw evidence, configuration and limitations:

1. [Matched Serving Interference Study](docs/results/2026-11-12-serving-interference/README.md): forced-length T4 replay shows load-sensitive background interference, but deep targets timed out; it does not measure answer quality.
2. [Real Answer Completion Validation](docs/results/2026-11-12-real-answer-validation/README.md): five-question idle A6000 diagnostic validates EOS-aware shallow sampling and two-stage deep answers.
3. [Matched Real-Answer Load Comparison](docs/results/2026-11-12-real-answer-load/README.md): four complete paired blocks, 16 cells and 60 target decisions. Higher arrival rates increased latency, but no queueing was observed; background delivery misses came from output caps. Load-aware routing gains remain unproven.
4. [Mid-point baseline, RTX 4080](docs/results/2026-11-15-baseline-4080/INTERPRETATION.md): 50 questions, 3 seeds, real queueing at calibrated light and contended rates. `(1,0)` is best per GPU-second at both rates; the cheaper of width and depth flips with load.
5. [Load ladder](docs/results/2026-11-15-load-ladder-4080/INTERPRETATION.md): the same cohort at four background rates, locating where depth stops being affordable.
6. [Representative 150-question cohort, assembled three seeds](docs/results/2026-11-16-representative-cohort-assembled-4080/INTERPRETATION.md): extra compute is worth 6 to 8 accuracy points; by correct on-time answers the best fixed action changes with load (intervals exclude zero); per GPU-second `(1,0)` still wins. The [original run](docs/results/2026-11-16-representative-cohort-4080/INTERPRETATION.md) is kept as the record of the GPU power problem.
7. [Load-adaptive controller, three seeds](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md): a frozen controller reading KV-cache usage stays within noise of the best fixed action at both rates and beats a load-blind mixture at the contended rate. It does not beat the best fixed action, and `(1,0)` still wins per GPU-second.
8. [Time-varying load, step and square schedules](docs/results/2026-11-28-time-varying-4080/INTERPRETATION.md): the frozen controller stays level with the best fixed action, `(4,0)`, under both schedules but does not beat it, so the issue #11 test fails. It uses about 30% fewer GPU-seconds than `(4,0)` for the same correct on-time answers, and it avoids the depth collapse in contended phases.
9. [Time-varying follow-up, one 609 s contended phase](docs/results/2026-11-29-long-phase-4080/INTERPRETATION.md): designed after the issue #11 fail. `(4,0)` still does not collapse, and the controller again ties it (fail). Whether the constant-rate collapse depends on GPU power state is open.
10. [Constant contended rate at the current power state](docs/results/2026-11-29-contended-power-state-4080/INTERPRETATION.md): at about 145 to 150 W, `(4,0)` no longer collapses at the contended rate (0.720 against 0.700 for `(1,0)`), while depth still does. The width half of the load flip depends on the GPU power state.
11. [Same-seed contended rerun and recalibration](docs/results/2026-11-29-same-seed-contended-4080/INTERPRETATION.md): on the 2026-11-22 seeds and traces, `(1,0)` minus `(4,0)` is now +0.011 [-0.022, +0.044]. The width collapse depended on the machine state, while background-only calibration rates moved only about 2%.
12. [RTX A6000 replication, five seeds](docs/results/2026-11-29-a6000-replication/INTERPRETATION.md): on a second GPU, with the KV cache pinned to the laptop size, depth collapses under contention and width does not. The controller frozen on the 4080 tracks the best fixed action at both rates without retuning.
13. [Cross-GPU comparison: RTX 4080 Laptop, RTX A6000, A100 and L4](docs/results/2026-11-30-cross-gpu/INTERPRETATION.md): depth collapses under contention on all four GPUs; width collapses on the A100 and L4, where the contended background alone fills the KV cache. The controller frozen on the 4080 tracks the best fixed action at all eight GPU and rate pairs without retuning, and `(1,0)` is cheapest per GPU-second everywhere.
14. [KV-cache saturation test, Arm A](docs/results/2026-12-02-kv-saturation-4080/INTERPRETATION.md): one GPU, one rate, one trace; only the KV cache size changes. Width collapses once the background alone fills the cache: at 40,000 tokens `(1,0)` minus `(4,0)` is +0.560 [+0.480, +0.640], and at 55,664 tokens it is within noise. Depth collapses at every size.
15. [Controllers v2 and v3 on the A100, three fresh seeds](docs/results/2026-12-02-controller-v3-a100/INTERPRETATION.md): `kv-switch` (depth while the 60 s mean KV usage is below a limit taken from the calibration, otherwise `(1,0)`) stays within noise of the best fixed action at both rates. Under contention it keeps 0.459 of background requests within the tight target, against 0.169 for `kv-ladder`, at twice the correct answers per GPU-second. The probe-based v2 is no better than random question flagging.
16. An A6000 changing-load pilot replayed six conditions on 50 questions. The frozen KV controller delivered more timely correct answers than cheap inference, with lower efficiency and 241 measurement-window preemptions. [Changing-load pilot](docs/results/2026-12-02-dynamic-load-pilot-a6000/README.md)
17. The offline success-probe evaluation covered all 500 MATH-500 questions. Across 44 paired comparisons, none showed a statistically clear accuracy gain while both policies met the modeled latency target in every fold. [Nested evaluation and feasibility audit](docs/results/2026-12-02-probe-evaluation/README.md)
18. Removing the width action from the A6000 controller cut its observed preemptions from 48 to zero on one 75-question panel. Fixed cheap inference still delivered more timely correct answers per attributed GPU-second. [Controller width ablation](docs/results/2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md)
19. The initial three-seed replication stopped during calibration because none of the tested rates produced contention. [Calibration measurements](docs/results/2026-12-02-controller-three-seed-replication-a6000/README.md)
20. A wider calibration range identified sustained rates of 2.5 and 4.5 requests/s. Across three seeds, fixed cheap inference delivered 3.216 timely correct answers per attributed GPU-second and the two-action controller delivered 1.993. [Absolute-rate replication](docs/results/2026-12-02-controller-absolute-ladder-a6000/INTERPRETATION.md)
21. An early-final pilot tested four strategies under changing load. Fixed early final delivered 77/100 timely correct answers and standard cheap inference delivered 81/100. [Early-final pilot](docs/results/2026-12-02-early-final-a6000/README.md)
22. On 50 further questions with the order reversed, early final improved efficiency. Its timely-accuracy interval still allowed a ten-percentage-point loss. [Independent early-final check](docs/results/2026-12-02-early-final-confirmation-a6000/README.md) · [Session accounting](docs/results/2026-12-02-early-final-a6000/session-accounting.json)
23. In 24 matched runs on recorded arrivals, adding a short final response after a 1,024-token cap raised timely correct answers from 212/324 to 225/324. The standard 2,048-token budget delivered 234/324. [Fixed-budget comparison](docs/results/2026-12-02-cap-ablation-a6000/README.md)
24. A 5,296-generation offline screen led to a live 1,536-token test. The midpoint saved 5.9% of target tokens. The lower confidence bound on its efficiency gain fell below the prespecified 5% threshold. [Offline screen](docs/results/2026-12-02-cap-ablation-a6000/MIDPOINT.md) · [Live midpoint](docs/results/2026-12-02-cap-ablation-a6000/midpoint-live/README.md) · [Budget decision](docs/results/2026-12-02-cap-ablation-a6000/PROJECT-DECISION.md)
25. Under sustained queueing on 480 fresh questions, fixed 1,536-token generation improved whole-server timely throughput by 7.1% over 2,048 tokens. Queue-aware shortening showed no measurable gain over random shortening at the same quota. [L40S results and cache follow-ups](docs/results/2026-12-03-queued-midpoint/PROJECT-DECISION.md) · [Initial A6000 allocation record](docs/results/2026-12-03-queued-midpoint-a6000/README.md)
26. A 48-run L40S sweep varied KV cache size, output cap and load. At the 7.98 requests/s peak with a 2,048-token cap, doubling the cache raised timely deliveries from 2.06 to 3.61 per second. The larger cache met the background deadline in 3/16 intervals. [Cache and output-budget sweep](docs/results/2026-12-03-cache-budget-load/README.md)
27. In the capacity follow-up with 48 targets per measurement, the larger cache improved timely throughput by 49.0% at 7.50 requests/s. The study also replayed recorded Azure bursts and compared routing policies at higher target-work shares. [Capacity, burst and routing results](docs/results/2026-12-03-capacity-followup/README.md)
28. Immediate admission and two FIFO pacing rates were compared in 48 matched runs. At the 7.98 requests/s peak, only 1/64 paced background intervals met the deadline measured from the original offer. Measuring from dispatch gave 64/64. [Admission pacing and end-to-end latency](docs/results/2026-12-04-admission-pacing/README.md)
29. The immediate-admission capacity study verified 25,760 measured offers across four workloads and 24 L40S runs. Eight runs repeated the exact 7.50 offers from the pacing study to check whether interval decisions held on replay. [Operating range and verification](docs/results/2026-12-04-immediate-capacity/README.md)
30. Four fresh panels confirmed 7.00 requests/s at both target shares. At 7.25 and 10% target work, the worst fresh background p95 reached 25.62 seconds. Six exact replays at 20% passed all 24 intervals. During the original 22.1-second pause, a second GPU on the same host generated at least 65,754 tokens. [Capacity confirmation and pause diagnosis](docs/results/2026-12-05-capacity-confirmation/README.md)
31. On four additional arrival patterns at 10% target work, 7.12 requests/s passed 16/16 intervals with a worst background p95 of 23.17 seconds. The matched 7.00 baseline also passed 16/16, with a worst p95 of 22.69 seconds. [Midpoint measurements and workload design](docs/results/2026-12-05-capacity-confirmation/rate-refinement/README.md)
32. Across four ten-minute BurstGPT excerpts, the worst background p95 reached 32.80 seconds at 7.00 reference requests/s and 34.01 seconds at 7.12. Of the shared background requests, 849 finished on time at 7.00 and missed the deadline at 7.12. [Rate comparison](docs/results/2026-12-05-long-burst-capacity/README.md) · [Within-interval timing control](docs/results/2026-12-05-long-burst-capacity/timing-control/README.md)
33. At 7.00, evenly spacing the same requests inside each 50-second interval cleared four deadline misses on one excerpt and introduced two on another. [Matched timing-control results](docs/results/2026-12-05-long-burst-capacity/timing-control/README.md)
34. The lower-rate screening audit verified 43,594 offers over 16 L40S starts. Reversing the rate order reproduced all 48 interval decisions at each rate. [Lower-rate measurements and confirmation](docs/results/2026-12-06-lower-burst-capacity/README.md)
35. On the two difficult held-out excerpts, 5.50 and 5.00 reference requests/s each passed 46/48 intervals over two repetitions. At 5.00 the worst p95 was 45.50 s. [Burst margin study](docs/results/2026-12-07-burst-margin/README.md)
36. On the same excerpts at 5.00, reducing the MATH cap from 2,048 to 1,536 tokens yielded 725 timely correct answers versus 739 out of 1,184 paired offers. Removing MATH entirely still left two background deadline misses. [Primary results and replica follow-up](docs/results/2026-12-09-burst-interference/README.md)
37. On 8,000 archived thinking traces, the confidence-based stopping rule that met the two-point accuracy margin saved 4.03% of thinking tokens. Targeting 25% savings cost 6.33 to 7.55 accuracy points. [Question-level cross-validation and token accounting](docs/results/2026-12-16-thinking-stops/README.md)
38. On 100 separate questions, a prompt router improved correct answers per generated token by 46.1% over direct answering but lost 16.69 accuracy points versus full thinking. The quality-constrained router always chose full thinking. In the independent-draft study, pressure changed four of 1,152 archived exits across the 72 questions scheduled for live scoring. [Budget choices, pressure audit and reproducible checks](docs/results/2026-12-16-budget-routing/README.md)
39. On the A100, `kv-switch` delivered 6.13% more timely correct answers per whole GPU-second than the strongest fixed action across independent light and busy runs. An earlier two-entry load rule came within 0.22% of the switch. In the continuous replay the switch gained just 0.09% over direct answering. [Matched rates and seed uncertainty across 17 series](docs/results/2026-12-16-whole-gpu/README.md)
40. At matched cost on 100 questions, short reasoning added 0.69 accuracy points over selectively spending the same tokens on direct answers [−3.30, +5.10]. A rule that answered every request saved 30.09% of generated tokens on 400 questions and missed the accuracy margin. [Allocation controls and transfer to separately generated answers](docs/results/2026-12-16-allocation/README.md)
41. Allowing a single intermediate answer to trigger a stop still missed the 25% thinking target at acceptable accuracy. Even with hindsight and free choice of probes, beating direct on correct answers per token required at least 1,126 wrong early returns among 6,400 paths. These included errors that full reasoning would also make. [Single-stream bounds and held-out policies](docs/results/2026-12-16-prefix-stopping/README.md)
42. Returning direct answers that finish within 768 tokens and restarting the others with full thinking saved 31.08% of output tokens. Accuracy fell by 2.81 points and matched a fixed-action mixture at the same cost within 0.02 points. [Direct-first experiment and five serving panels](docs/results/2026-12-16-direct-first/README.md)
43. In the registered six-block live test, an adaptive rule that differs from one comparator in only two blocks, with identical counts and durations elsewhere, cannot clear the lower bound. [Exact resampling check and post-run diagnostics](docs/results/2026-12-16-pressure-resolution/README.md)
44. Using arrival times alone, a backlog estimate flagged all four unsafe transfer schedules with one false interval alarm. The ten-second peak had lower average latency error. A refit missed an unsafe schedule. [Burst preflight comparisons and limitations](docs/results/2026-12-16-burst-preflight/README.md)
45. Across 12 comparisons with individual answer times, a fixed action won on average between the two original deadlines. One narrow 4080 light-load win occurred with exactly the same deep action on every offer. [Deadline curves and action audit](docs/results/2026-12-16-deadline-sensitivity/README.md)
46. On the first L40S replica pair, two replicas passed 12/12 intervals versus 11/12 for one. Timely correct MATH answers rose from 178 to 183 while the rate per active GPU-hour fell 48.2%. The reversed-order repetition is required. [Provisional results and paired answers](docs/results/2026-12-16-replica-interim/README.md)
47. Canceling four parallel direct samples once the winner was certain preserved every selected answer and saved 3.91% of output. Serial voting saved 28.65% but required 2.34 times as many decode rounds. [Vote cancellation and A6000 timing bounds](docs/results/2026-12-16-vote-cancellation/README.md)
48. Under changing load on the A100, server request limits of 64, 128 and 256 gave hindsight per-phase headroom over (1,0) of +0.044, +0.056 and +0.033 correct within the loose target; the 64 minus 128 difference was -0.011 [-0.042, +0.018]. `kv-switch` did not beat (1,0) at any limit. [Request-limit study](docs/results/2026-12-16-request-limit-a100/INTERPRETATION.md)

Each W&B run holds metrics and settings only; questions, model outputs and per-job records stay in the committed `summary.json` and `scored.jsonl` files of each folder.

The December A6000 and L40S reports include per-condition measurements, scored outcomes and hashes identifying the raw inputs. Full response traces and server telemetry are retained in the cluster archive. [Reproduction and archive layout](docs/cluster-dynamic-load.md)

Reproduction: [matched replay](docs/matched-serving.md), [idle real answers](docs/real-answer-validation.md), and [real-answer load comparison](docs/real-answer-load.md). The reports retain the failed setup attempt and final allocation accounting. GPU experiments require an explicitly provisioned server; the local tests do not allocate GPUs.

## Offline controller work and quality analysis

[December 8 analysis and figures](docs/results/2026-12-08-controller-work-quality/README.md) separates actual paired budget/quality results from fixed-trace tail accounting. At the 1,536-token cap, hindsight selection at the existing quota covers 0.66% / 1.27% of total output in the 10% / 20% target-work conditions. These are output-token estimates, not GPU-time or throughput bounds. The package includes preserved inputs, scripts and presentation notes; no new GPU experiments were run.
