
# Load-aware test-time compute routing (Team 24, COMS 6998 HPML)

When an LLM server is busy, a request that "thinks more" (longer reasoning, or more parallel samples) slows down everyone else, not just itself. This project asks whether choosing the amount of test-time compute per question, and per server load, beats any fixed strategy on correct answers per GPU-second at a p95 latency target.

**No tested controller has established a repeatable throughput advantage over the best fixed action under changing load.** In nine repeated comparisons using whole GPU time, two adaptive point estimates were positive. Both changed sign across serving seeds. Combining separately reset light and busy runs gave a larger gain, but a simple per-load choice captured nearly all of it on the A100. [Whole-device measurements](docs/results/2026-12-16-whole-gpu/README.md) · [Deadline and action checks](docs/results/2026-12-16-deadline-sensitivity/README.md)

In the five-seed A100 light-to-contended replay, `kv-switch` delivered 535/750 timely correct answers and the best fixed action delivered 533/750. The paired difference was +0.27 percentage points (95% CI −3.20 to +3.47). [Recovered A100 measurements](docs/results/2026-12-02-a100-switching-load/README.md)

On 6,400 archived thinking paths, allowing a single intermediate answer to trigger a stop saved at most 5.44% of thinking tokens among the learned rules that met the quality margin. A prompt-based direct-or-full rule and a direct-first restart rule each saved about 30% of total generation. Both missed the margin. On 100 separate confirmation questions, the registered draft-based policy saved 30.73% of thinking tokens. Paying for the draft increased total generation by 14.35%. Its live comparison is pending. [Early exits](docs/results/2026-12-16-prefix-stopping/README.md) · [Prompt allocation](docs/results/2026-12-16-allocation/README.md) · [Restarts](docs/results/2026-12-16-direct-first/README.md)

**On the hardest BurstGPT excerpt, background traffic alone exceeded the 24.75-second p95 deadline on one L40S.** At a reference peak of 5.00 requests/s, the worst background p95 was 45.95 s with a 2,048-token MATH cap, 44.90 s with a 1,536-token cap and 39.04 s with MATH requests removed. Each condition passed 46 of 48 intervals across two excerpts and two repetitions. All six misses occurred in the same 50-second interval. [Burst interference study](docs/results/2026-12-09-burst-interference/README.md) · [Per-interval measurements](docs/results/2026-12-09-burst-interference/primary/intervals.csv)

On the four original ten-minute excerpts at 10% target work, 7.00 reference requests/s passed 41/48 intervals and 7.12 passed 35/48. At 6.50, 45/48 passed in both repetitions. At 6.00, all 48 passed twice, but only 46/48 passed on four held-out excerpts, with a worst p95 of 57.90 s. The reference peak is the busiest fixed 50-second interval in the background workload before substituting MATH questions. [7.00 and 7.12 results](docs/results/2026-12-05-long-burst-capacity/INTERPRETATION.md) · [Held-out results](docs/results/2026-12-06-lower-burst-capacity/README.md) · [5.00 and 5.50 follow-up](docs/results/2026-12-07-burst-margin/README.md)

The earlier square-wave workloads used the same immediate admission, 111,328-token KV cache and 2,048-token generation cap. At 7.00 requests/s they passed all 48 intervals tested at 10% target work and all 32 at 20%. At 10%, 7.12 also passed all 16 intervals in its four-pair test. The table gives the square-wave results. [7.12 follow-up](docs/results/2026-12-05-capacity-confirmation/rate-refinement/README.md) · [Fresh-panel results](docs/results/2026-12-05-capacity-confirmation/measurements.md) · [Original capacity sweep](docs/results/2026-12-04-immediate-capacity/README.md)

| Reference peak (requests/s) | Original at 10% | Confirmation at 10% | Midpoint study at 10% | Original at 20% | Confirmation at 20% |
|---:|---:|---:|---:|---:|---:|
| 7.00 | 16/16 | 16/16 | 16/16 | 16/16 | 16/16 |
| 7.12 | — | — | 16/16 | — | — |
| 7.25 | 16/16 | 13/16 | — | 14/16 | — |
| 7.50 | 16/16 | — | — | 13/16 | — |

An earlier run with identical 7.50 offers passed 15/16 intervals at 10% target work and 14/16 at 20%. [Matched interval results](docs/results/2026-12-04-immediate-capacity/anchor-repeat.csv)

In the higher-load L40S routing test, the queue-aware and random policies each shortened one third of targets. The queue-aware policy delivered 2.6% fewer timely requests per second at 10% target work and 2.8% fewer at 20%. [Routing comparison](docs/results/2026-12-03-capacity-followup/README.md)

The latest measured results on the RTX 4080 are the [time-varying load run](docs/results/2026-11-28-time-varying-4080/INTERPRETATION.md), the [three-seed controller run](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md), the [assembled three-seed 150-question run](docs/results/2026-11-16-representative-cohort-assembled-4080/INTERPRETATION.md) and the [50-question baseline](docs/results/2026-11-15-baseline-4080/INTERPRETATION.md); every logged run is also in Weights & Biases at [forge.coreweave.com/wandb/hpml-final-project-team24/latte](https://forge.coreweave.com/wandb/hpml-final-project-team24/latte) (public, tag `rtx4080-laptop`). Start with [independent evaluation](docs/evaluation.md) and [matched serving](docs/matched-serving.md). Per-machine light and contended background rates come from the [sustained calibration](docs/sustained-calibration.md). Historical numerical results below are exploratory. The latest original scripts had test-set operating-point selection; the corrected 07/08 entry points invoke 09_evaluate.py, with historical code archived in legacy/.

## Repository layout

| Folder            | What it is                                                                               |
| ----------------- | ---------------------------------------------------------------------------------------- |
| `tcr_pipeline_full/tcr_pipeline/` | Current pipeline: labeling, probe features, load measurements, report. Start here.       |
| `Pilot_Test/`   | First pilot (LATTE, 150 questions). Superseded by `tcr_pipeline_full/tcr_pipeline/`, kept for reference. |
| `cluster/` | Serving experiment launchers, workload generation, analysis and verification. |
| `docs/results/` | Dated experiment reports, protocols, figures and machine-readable measurements. |

## Setup in one line

An action is `a = (N, B)`: N parallel samples (majority vote) and a thinking budget of B tokens (B=0 is non-thinking mode, capped at 1024 tokens).

- Model: Qwen3-1.7B. Data: MATH-500. Server: vLLM 0.32.0.
- Tested on an RTX 4080 Laptop GPU (12 GB) under WSL2.
- The later A6000 and L40S serving experiments evaluated direct answers with output caps up to 2,048 tokens. The L40S studies also used MATH questions outside MATH-500. [Serving protocols](docs/cluster-dynamic-load.md)

## Main results so far (`tcr_pipeline_full/tcr_pipeline/tcr_results/main/report/overnight_report.md`)

Accuracy of majority vote over N samples (500 questions, 16 traces each):

| N \ B | 0     | 256   | 512   | 1024  | 2048  |
| ----- | ----- | ----- | ----- | ----- | ----- |
| 1     | 0.658 | 0.233 | 0.427 | 0.629 | 0.766 |
| 4     | 0.723 | 0.238 | 0.444 | 0.653 | 0.791 |
| 16    | 0.769 | 0.242 | 0.453 | 0.670 | 0.808 |

Increase in background p95 latency caused by an extra stream of requests using action (N, B), against a control with no extra stream:

| Load (fraction of capacity 2.78 req/s) | (1,0)  | (4,0)  | (1,2048) | (4,2048) |
| -------------------------------------- | ------ | ------ | -------- | -------- |
| 0.5                                    | -0.4 s | +1.5 s | +2.9 s   | +9.3 s   |
| 0.8                                    | +0.8 s | +3.1 s | +4.3 s   | +41 s    |
| 1.0                                    | +1.5 s | +2.9 s | +1.7 s   | +33 s    |

Takeaways:

- Depth acts like a switch: at N=1, thinking to 256 or 1024 tokens is worse than not thinking.
- Width in non-thinking mode is cheap: B=0 with N=16 reaches 0.769, about the same as one 2048-token trace.
- Under load the affordable set of actions shrinks: (4,2048) is harmless at 0.5 load but breaks the 41 s target at 0.8.

## Caveats

- In B=0, 22% of samples hit the 1024-token cap and have no answer (accuracy is 0.84 among those that finished), so B=0 accuracy is a lower bound.
- Two repetitions per cell. Differences under about 3 s are noise.
- One model, one GPU, synthetic fixed-length requests. The sweep measured N only up to 4.

## Reproduce

The repository is private: clone it with an account that has access (for example after `gh auth login`). Cluster and cloud jobs take the code as a git bundle (see `docs/cluster-runs.md`).

```bash
cd tcr_pipeline_full/tcr_pipeline
python run_pipeline.py smoke        # 10-25 min, must print SMOKE OK
python run_pipeline.py main --hours 48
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
