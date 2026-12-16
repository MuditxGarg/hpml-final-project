# Should an unfinished direct answer trigger full reasoning?

**A 768-token cutoff saved 31.08% of generated tokens and lost 2.81 accuracy points against full thinking.** At that same token budget a random mixture of fixed actions was within 0.02 points of the rule. No tested cutoff qualified on both quality and savings. Five separate serving panels also showed lower eventual accuracy than full thinking.

This CPU experiment reused existing Qwen3-1.7B generations. Start a direct answer. If it ends within 768 tokens, return it. Otherwise discard those 768 tokens and start a full thinking answer. There is no verifier and the decision uses no grade. The rule escalated 2,067 of 6,400 direct samples (32.30%). [Design](design.md) · [Scores and paired intervals](results.json) · [Per-question expectations](outcomes.csv)

## Where the losses came from

The answer to the routing question differs for the two groups. Among interrupted attempts, continuing the original direct answer to 2,048 was correct 40.54% of the time. Starting full reasoning reached 47.91%. Replacing those continuations raised total accuracy by 2.38 points over an ordinary direct answer.

But finishing quickly did not certify the answer. The accepted direct generations were 86.66% correct. Pairing each of them with all 16 full-depth paths on the same question yielded 5,676 losses and 2,801 gains relative to full thinking. The 2,875 net losses over 102,400 within-question pairs account for the entire 2.81-point gap. The pairs estimate conditional expectations. There are only 400 distinct evaluation questions.

| Direct cutoff | Restarted | Accuracy | Tokens saved vs full | Accuracy change vs full, points [95% interval] |
|---|---:|---:|---:|---:|
| 256 | 85.47% | 76.53% | −5.05% | −0.42 [−1.08, 0.00] |
| 512 | 50.25% | 74.86% | 17.27% | −2.10 [−3.22, −1.05] |
| 640 | 40.28% | 74.49% | 24.79% | −2.47 [−3.83, −1.12] |
| **768** | **32.30%** | **74.15%** | **31.08%** | **−2.81 [−4.32, −1.33]** |
| 896 | 26.72% | 73.78% | 35.34% | −3.17 [−4.82, −1.54] |
| 1,024 | 22.53% | 73.71% | 38.45% | −3.25 [−4.98, −1.53] |
| 1,280 | 15.81% | 73.63% | 43.59% | −3.32 [−5.23, −1.40] |
| 1,536 | 11.73% | 73.65% | 46.43% | −3.31 [−5.39, −1.22] |
| 2,048 | 6.78% | 73.41% | 49.69% | −3.54 [−5.82, −1.27] |

The primary rule used 1,180.1 tokens per offer, including 522.8 spent on the initial direct attempt. It yielded 0.628 correct per 1,000 tokens versus 0.994 for direct. An additional cost equivalent to 322 generated tokens per restart would consume the remaining headroom above 25% savings. The estimate excludes prefill, context switching and scheduling. On levels 1–3 the rule saved 56.81% and lost 3.74 accuracy points. On levels 4–5 it saved only 12.49% and lost 1.97 points.

At 768, escalating on missing normalized keys changed no scores. Retrying with an independent direct sample reached 72.21% accuracy at 44.83% savings. The [best prompt-independent mixture](../2026-12-16-allocation/README.md) at the primary rule’s cost reached 74.17%, for a difference of −0.02 points [−1.12, +1.02]. Some longer cutoffs improved on the equal-cost reference, but all missed the required quality margin.

## Separately generated serving answers

Apply the same 768 threshold using only the recorded direct generation length, charge that prefix on interruption, and use the full run's answer from the same question and serving seed. Each question has three repetitions. The last workload has a different cohort that overlaps the other four. No panel was used to tune the rule.

| Workload | Restarted | Correct | Tokens saved | Accuracy change vs full, points [95% interval] |
|---|---:|---:|---:|---:|
| [4080 light](../2026-11-22-controller-150q-three-seeds-4080/README.md) | 120 / 357 | 260 / 357 | 30.93% | −3.64 [−7.56, +0.28] |
| 4080 busy | 125 / 357 | 259 / 357 | 29.04% | −2.52 [−6.72, +1.40] |
| [A6000 light first](../2026-11-30-varying-load-a6000/README.md) | 118 / 357 | 256 / 357 | 31.71% | −4.20 [−8.40, −0.28] |
| A6000 busy first | 123 / 357 | 257 / 357 | 30.37% | −5.32 [−9.52, −1.68] |
| [A6000 absolute ladder workload](../2026-12-02-controller-absolute-ladder-a6000/README.md) | 61 / 186 | 128 / 186 | 30.16% | −7.53 [−14.52, −1.61] |

The original direct and deep cells had different queues. The transfer check is limited to eventual grades and generated tokens. It assumes shortening a generation cap preserves the prefix. It cannot combine the original latencies into an observed restart latency.

## Reproduce on CPU

Use the [CPU environment](../../evaluation.md). The first command verifies the tables using only the standard library. It enumerates all 16 × 16 within-question pairs for thinking restarts, and all distinct pairs for direct retries. The estimator instead integrates over restart outcomes. Its 10,000 paired bootstrap draws retain question clusters and recompute the equal-cost comparison. All sensitivity intervals are pointwise. These previously examined development questions exclude the 100 independent-draft confirmation questions.

~~~sh
dir=docs/results/2026-12-16-direct-first
python3.12 "$dir/verify.py"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
out=evaluation-results/direct-first-replay
python tcr_pipeline_full/tcr_pipeline/direct_first.py --output "$out"
cmp "$out/outcomes.csv" "$dir/outcomes.csv"
cmp "$out/results.json" "$dir/results.json"
~~~

CPU job `14456693` scored the rules. Job `14456708` verified 4,400 question and rule combinations and all five serving panels. [Estimator](../../../tcr_pipeline_full/tcr_pipeline/direct_first.py) · [Independent check](verify.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_direct_first.py)
