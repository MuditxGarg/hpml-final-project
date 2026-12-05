
# Load-aware test-time compute routing (Team 24, COMS 6998 HPML)

When an LLM server is busy, a request that "thinks more" (longer reasoning, or more parallel samples) slows down everyone else, not just itself. This project asks whether choosing the amount of test-time compute per question, and per server load, beats any fixed strategy on correct answers per GPU-second at a p95 latency target.

**Latest serving result.** On an NVIDIA L40S with a 111,328-token KV cache, immediate admission and fixed 2,048-token generation, **7.00 reference requests/s** met the 24.75-second background p95 deadline at both target shares. The reference rate describes the background workload before some work is replaced with MATH questions. Four matched workloads covered 24 runs and 25,760 measured requests. [Capacity report and figure](docs/results/2026-12-04-immediate-capacity/README.md)

| Reference peak (requests/s) | Passing intervals at 10% target work | Passing intervals at 20% target work |
|---:|---:|---:|
| 7.00 | 16/16 | 16/16 |
| 7.25 | 16/16 | 14/16 |
| 7.50 | 16/16 | 13/16 |

The previous run with identical 7.50 offers passed 15/16 and 14/16 intervals. At 7.25 and 20% target work, the two misses occurred on one workload during and after a 22-second pause in generation. [Matched repeats](docs/results/2026-12-04-immediate-capacity/anchor-repeat.csv) · [Pause analysis](docs/results/2026-12-04-immediate-capacity/serving-pause.md)

In the higher-load routing comparison, queue-aware shortening delivered 2.6% and 2.8% less timely work than random shortening at the same quota. Increasing KV cache capacity produced the clearest serving gain. FIFO admission pacing subsequently reduced throughput when latency was timed from the original offer. [Controller and cache comparisons](docs/results/2026-12-03-capacity-followup/README.md) · [Pacing experiment](docs/results/2026-12-04-admission-pacing/README.md)

The latest measured results on the RTX 4080 are the [three-seed controller run](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md), the [assembled three-seed 150-question run](docs/results/2026-11-16-representative-cohort-assembled-4080/INTERPRETATION.md) and the [50-question baseline](docs/results/2026-11-15-baseline-4080/INTERPRETATION.md); every logged run is also in Weights & Biases at [forge.coreweave.com/wandb/hpml-final-project-team24/latte](https://forge.coreweave.com/wandb/hpml-final-project-team24/latte) (public, tag `rtx4080-laptop`). Start with [independent evaluation](docs/evaluation.md) and [matched serving](docs/matched-serving.md). Per-machine light and contended background rates come from the [sustained calibration](docs/sustained-calibration.md). Historical numerical results below are exploratory. The latest original scripts had test-set operating-point selection; the corrected 07/08 entry points invoke 09_evaluate.py, with historical code archived in legacy/.

## Repository layout

| Folder            | What it is                                                                               |
| ----------------- | ---------------------------------------------------------------------------------------- |
| `tcr_pipeline_full/tcr_pipeline/` | Current pipeline: labeling, probe features, load measurements, report. Start here.       |
| `cluster/` | Experiment launchers, workload generation, analysis and verification. |
| `docs/results/` | Dated reports, figures, protocols and machine-readable measurements. |
| `Pilot_Test/`   | First pilot (LATTE, 150 questions). Superseded by `tcr_pipeline_full/tcr_pipeline/`, kept for reference. |

## Setup in one line

An action `a = (N, B)` uses N parallel samples and a thinking budget of B tokens. The current live experiments allow up to 2,048 output tokens in non-thinking mode (`B=0`). The historical sweep below capped that mode at 1,024.

- Qwen3-1.7B on vLLM 0.32.0, using MATH-500 and additional held-out MATH questions for the later serving studies.
- Serving experiments used an RTX 4080 Laptop GPU (12 GB), an RTX A6000 and an L40S. Calibration is specific to each machine and run.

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

The CPU suite uses Python 3.12 and the dependencies in `requirements-eval.txt`. All 148 tests passed for the capacity study. The published request timings also support a CPU-only check of all six capacity results. [Environment and tests](docs/evaluation.md) · [Recalculate the background p95s](docs/cluster-dynamic-load.md#check-the-published-capacity-results) · [Test results](docs/results/2026-12-04-immediate-capacity/cpu-tests.xml)

For the original GPU pipeline, run the following from the repository root.

```bash
cd tcr_pipeline_full/tcr_pipeline
python run_pipeline.py smoke        # 10-25 min, must print SMOKE OK
python run_pipeline.py main --hours 48
```

Details and the file list are in `tcr_pipeline_full/tcr_pipeline/README.md`.

## Next

Replay the 7.25 requests/s, 20% workload that missed two intervals on one panel. During the first miss, 35 requests were running while generation paused for 22.1 seconds. Capture engine-step and host CPU timing across fresh server starts. Confirm 7.00 at both shares and 7.25 at 10% on new panels before adopting those limits. [Serving pause and follow-up](docs/results/2026-12-04-immediate-capacity/serving-pause.md)

The B=0 cap check, token-cost surrogate, nested success-probe evaluation, matched real-answer harness and frozen KV controller are already implemented. Historical results above retain their original settings.

## Latest experiment reports

The reports are listed in chronological order.

1. [Matched Serving Interference Study](docs/results/2026-11-12-serving-interference/README.md): forced-length T4 replay shows load-sensitive background interference, but deep targets timed out; it does not measure answer quality.
2. [Real Answer Completion Validation](docs/results/2026-11-12-real-answer-validation/README.md): five-question idle A6000 diagnostic validates EOS-aware shallow sampling and two-stage deep answers.
3. [Matched Real-Answer Load Comparison](docs/results/2026-11-12-real-answer-load/README.md): four complete paired blocks, 16 cells and 60 target decisions. Higher arrival rates increased latency, but no queueing was observed; background delivery misses came from output caps. Load-aware routing gains remain unproven.
4. [Mid-point baseline, RTX 4080](docs/results/2026-11-15-baseline-4080/INTERPRETATION.md): 50 questions, 3 seeds, real queueing at calibrated light and contended rates. `(1,0)` is best per GPU-second at both rates; the cheaper of width and depth flips with load.
5. [Load ladder](docs/results/2026-11-15-load-ladder-4080/INTERPRETATION.md): the same cohort at four background rates, locating where depth stops being affordable.
6. [Representative 150-question cohort, assembled three seeds](docs/results/2026-11-16-representative-cohort-assembled-4080/INTERPRETATION.md): extra compute is worth 6 to 8 accuracy points; by correct on-time answers the best fixed action changes with load (intervals exclude zero); per GPU-second `(1,0)` still wins. The [original run](docs/results/2026-11-16-representative-cohort-4080/INTERPRETATION.md) is kept as the record of the GPU power problem.
7. [Load-adaptive controller, three seeds](docs/results/2026-11-22-controller-150q-three-seeds-4080/INTERPRETATION.md): a frozen controller reading KV-cache usage stays within noise of the best fixed action at both rates and beats a load-blind mixture at the contended rate. It does not beat the best fixed action, and `(1,0)` still wins per GPU-second.
8. [Changing-load development pilot, A6000](docs/results/2026-12-02-dynamic-load-pilot-a6000/README.md): 50 questions and one serving seed; the controller improves timely answer quality over cheap inference but loses on attributed efficiency, with 241 preemptions.
9. [Recovered-feature nested evaluation](docs/results/2026-12-02-probe-evaluation/README.md): complete 500-question evaluation and fold-level feasibility audit; no positive paired accuracy interval survives requiring both policies to be feasible in every fold.
10. [Controller width ablation, A6000](docs/results/2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md): one complete 75-question seed block; removing width improves efficiency over the old controller and eliminates observed preemptions, but cheap inference still wins. All 64 condition/phase background checks passed. The study used 1h 35m 35s of GPU allocation; both study jobs have ended.
11. [Initial three-seed calibration](docs/results/2026-12-02-controller-three-seed-replication-a6000/README.md) stopped before target comparisons when the burst-scaled ladder missed contention.
12. [Absolute-ladder controller replication](docs/results/2026-12-02-controller-absolute-ladder-a6000/INTERPRETATION.md) completed 3 serving seeds, 24 cells and 1,575 target decisions with new sustained rates.
13. [Early-final serving pilot](docs/results/2026-12-02-early-final-a6000/README.md) compared four target strategies on a disjoint 50-question cohort under changing load. Fixed early final delivered 77/100 timely correct answers and standard cheap delivered 81/100.
14. [Independent early-final check](docs/results/2026-12-02-early-final-confirmation-a6000/README.md) measured both fixed strategies on 50 further questions with standard cheap first. The controller replication and the two early-final experiments used a combined 5 h 22 min 21 s of GPU allocation. [Session accounting](docs/results/2026-12-02-early-final-a6000/session-accounting.json)
15. The [three fixed budgets on recorded arrivals](docs/results/2026-12-02-cap-ablation-a6000/README.md) ran 972 target offers in 24 matched cells. Short final requests improved accuracy over the cap alone.
16. The [live 1,536-token midpoint](docs/results/2026-12-02-cap-ablation-a6000/midpoint-live/README.md) ran 648 target offers in 18 matched cells following a [5,296-generation offline screen](docs/results/2026-12-02-cap-ablation-a6000/MIDPOINT.md). Read the [combined decision](docs/results/2026-12-02-cap-ablation-a6000/PROJECT-DECISION.md) for candidate selection and uncertainty.
17. The sustained-queue study compared fixed budgets and equal-share routing on 480 fresh questions. Its cache tests replayed two background traces and one mixed-traffic trace. [Full decision and measurements](docs/results/2026-12-03-queued-midpoint/PROJECT-DECISION.md)
18. The cache and budget experiment completed 48 runs on 192 further MATH questions at three loads. [Paired outcomes, throughput, latency and memory](docs/results/2026-12-03-cache-budget-load/README.md)
19. The capacity, Azure burst and higher target-share experiments completed 64 matched runs on 1,644 distinct MATH questions. [Results, figure and independent verification](docs/results/2026-12-03-capacity-followup/README.md)
20. The admission pacing experiment compared immediate release with two FIFO pacing rates in 48 matched runs on 1,260 fresh MATH questions. [End-to-end latency, throughput and verification](docs/results/2026-12-04-admission-pacing/README.md)
21. The immediate-admission capacity experiment ran three reference peaks and two target shares on four matched panels. It rechecked all 25,760 offers and compared 32 intervals with the earlier 7.50 measurements. [Operating limits and matched repeats](docs/results/2026-12-04-immediate-capacity/README.md)

The December reports include the per-condition results, scored outcomes, timing tables where available, and hashes identifying the archived raw inputs. The low-level server logs, full response traces and model caches are retained outside Git. [Reproduction and archive layout](docs/cluster-dynamic-load.md)

Reproduction: [matched replay](docs/matched-serving.md), [idle real answers](docs/real-answer-validation.md), and [real-answer load comparison](docs/real-answer-load.md). The reports retain the failed setup attempt and final allocation accounting. GPU experiments require an explicitly provisioned server; the local tests do not allocate GPUs.
