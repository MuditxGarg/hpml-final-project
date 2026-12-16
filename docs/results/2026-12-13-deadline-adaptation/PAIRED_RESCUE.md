# Paired short repair versus deep restart

## Execution and integrity

Job 14240824 completed on ins080, one RTX A6000, December 4, 2026 13:58:05–14:53:33 America/New_York. Total allocation was 55m28s including preparation, within the authorized 120 minutes. Slurm reports COMPLETED, exit 0:0, and the allocation has ended. No replacement job was submitted.

All 3,000 action attempts completed: 500 questions × three existing first responses × two actions. Both actions cover the same 1,500 first responses, initially 1,067 correct and 433 wrong. Downloaded response SHA-256 matches the remote accounting record; task-file hash matches the collection manifest. Successful HTTP completion does not imply an uncapped or useful answer.

Short repair sees the original question and first response and receives at most 256 output tokens. Deep restart sees the original question only, receives up to 2048 thinking tokens and a forced answer phase up to 128 tokens. Missing boxed answers fall back to the first answer, as specified before collection. Otherwise the new answer replaces the first, including when that damages a correct answer. No gold labels were supplied to generation.

## Primary results

| Metric | Short repair | Deep restart |
|---|---:|---:|
| Repairs among 433 initially wrong | 2 (0.46%) | 186 (42.96%) |
| Damage among 1067 initially correct | 1 (0.094%) | 101 (9.47%) |
| Net additional correct answers | +1 | +85 |
| Final accuracy (first-answer baseline 71.13%) | 71.20% | 76.80% |
| Accuracy change, percentage points | +0.067 | +5.67 |
| Question-bootstrap 95% interval for change | −0.13 to +0.33 points | +2.80 to +8.33 points |
| Mean additional output tokens | 217.07 | 1720.01 |
| Mean total output tokens including first answer | 939.47 | 2442.42 |
| Mean additional input tokens, summing phases | 891.42 | 1968.58 |
| Change in correct/output-token efficiency | −23.03% | −68.07% |
| No-new-answer fallbacks | 959 (63.93%) | 0 |
| Observed action duration, mean / p95 | 1.86 / 2.34 s | 14.62 / 18.68 s |

Repair-rate 95% intervals are 0–1.20% (short repair) and 36.51–49.51% (deep). Damage-rate intervals are 0–0.289% and 7.32–11.85%, respectively. Intervals resample 500 questions with all three first responses and both actions kept together, rather than treating 1500 responses as independent questions.

Durations are client-observed times in a mixed eight-worker collection, with different numbers of server calls per action. They are not isolated latency benchmarks or marginal GPU-seconds. Allocation time cannot be partitioned into per-action GPU costs from these records. Input-token counts capture repeated context, including the deep answer phase; completion-token efficiency omits prefill costs.

## Short-repair failure mode

969/1500 repair responses reached the 256-token limit. 959 produced no extractable boxed answer and therefore preserved the first answer. Inspection of raw capped examples shows lengthy re-derivations and step-by-step restatements rather than a compact revised answer. The low damage rate is substantially protected by the fallback; it is not evidence that the model reliably knows when to preserve a correct solution.

This invalidates the usefulness of this particular short critique-and-revise action under its frozen prompt/output cap. It does not establish that all self-correction methods fail. Increasing the budget blindly would weaken the efficiency objective; a concise answer-first or explicitly structured revision would be a different intervention requiring new evidence.

Deep phases reached their caps on 806 thinking responses and 136 answer responses. Under the frozen scoring rule, an extractable boxed answer is retained even when the phase is capped. The zero fallback count does not imply every phase finished naturally. The deep action's forced final-answer phase also differs from unrestricted natural reasoning.

## Previously specified low-confidence subset

The out-of-fold predicted-first-correctness <0.5 subset includes 362 first responses (257 wrong, 105 correct). The threshold and predictor come from the previous first-answer audit, not rescue-outcome tuning.

| Metric | Short repair | Deep restart |
|---|---:|---:|
| Repairs / initial errors | 2/257 (0.78%) | 71/257 (27.63%) |
| Damage / initially correct | 0/105 | 45/105 (42.86%) |
| Final accuracy (subset baseline 29.01%) | 29.56% | 36.19% |
| Mean extra output tokens | 248.52 | 2075.55 |
| Fallbacks | 333/362 | 0/362 |

The deep net gain is +26 answers, but the question-bootstrap accuracy-gain interval is 0.00 to +14.33 percentage points. Low confidence alone is not a reliable indicator that replacement will be safe: nearly 43% of initially correct answers in this subset are damaged. A zero observed damage count or a degenerate empirical bootstrap interval for short repair is not proof of zero future risk.

## Recommendation

Neither action currently supports the original claim of better compute efficiency. Deep restart is the useful accuracy baseline: its net quality gain is real in this exploratory paired collection, but its cost is too high for indiscriminate deployment. The present short-repair action should not be integrated as-is; it largely spends tokens without delivering a revised answer.

The next work can stay on CPU: use these actual paired rescue outcomes to test whether first-response features predict *net rescue benefit*, including damage and cost, instead of merely predicting first-answer error. Keep question-grouped evaluation and a no-rescue action. This is a concrete improvement over the previous cross-run historical estimate. Do not tune and report on the same folds or describe the repeated MATH-500 exploration as untouched validation.

If a new repair experiment is considered later, first redesign the output contract to deliver a compact final answer within the cap; keep both originally correct and wrong cases and compare against this frozen baseline. That requires new GPU authorization. No additional GPU resource was requested for this analysis.

## Artifacts and limits

`analysis.json` contains all metrics and clustered intervals; `collection/scored.jsonl` contains derived outcomes; `collection/responses.jsonl` retains all raw phase responses, token probabilities and usage. `accounting.txt`, environment, hardware, server command and logs preserve provenance. Reproduce scoring with `score.py --run .../collection` and aggregation with `analyze_results.py` from the prototype directory.

One model, one GPU, three first responses per question, one rescue sample per action per first response, repeatedly explored MATH-500, and no background-load/SLO experiment. The reported improvement is offline answer quality, not demonstrated load-aware routing or GPU-second efficiency. The original first responses were collected in an earlier allocation; this experiment compares the two additional actions applied to those fixed responses.
