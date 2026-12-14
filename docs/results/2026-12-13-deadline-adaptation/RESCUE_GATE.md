# Learning net rescue benefit from actual paired outcomes

## Outcome

The learned gate does not improve on returning the first answer under the prespecified correctness/token objective. Every held-out decision selects the first-answer action. Accounting for additional input tokens at either sensitivity weight leaves this conclusion unchanged. This is an observed collapse to the baseline, not a proof that the predictor generalizes safely or that every possible rescue policy fails.

A stronger diagnostic is the exact label-informed optimum on this particular realized action table: even perfect hindsight selection improves output-token efficiency by only **0.145%**, choosing four rescues out of 1500. This is not an implementable policy or a population bound, but shows that prediction error alone cannot explain the lack of meaningful efficiency gains for these recorded actions.

## Data and evaluation

500 MATH-500 questions, three first responses each, paired with both recorded actions from job 14240824. Exact ID/sample joins verified initial correctness against the previous scored first responses. The actions are stop, short repair, and deep restart with forced final answer; their original fallback rule is unchanged.

Features are the ten runtime-observable features of the first response: log prompt/output length, boxed-answer presence, finish flag, log answer length, and five log-probability summaries. No rescue output, gold, question identity or previously fitted correctness prediction is used as a feature. Prior OOF predictions were deliberately excluded to avoid leaking labels across the new nested folds.

Five outer question folds and three inner question folds select HGB complexity (7 or 15 leaves, 100 iterations, min leaf 50, L2 10). Every fold selected 7 leaves. Separate models predict unconditional repair probability, damage probability, extra output and extra input cost for each action. Inner selection minimizes prediction MSE with token targets scaled by 1000; model selection never sees outer outcomes. The decision uses predicted repair minus damage minus training-fold baseline efficiency times incremental cost. Stop has zero incremental utility. No evaluation-outcome threshold search was performed.

## Held-out policies: output-token objective

| Policy | Accuracy | Repairs | Damage | Mean total output tokens | Choices: stop / repair / deep |
|---|---:|---:|---:|---:|---:|
| First answer | 71.13% | 0 | 0 | 722.41 | 1500 / 0 / 0 |
| Learned net-benefit gate | 71.13% | 0 | 0 | 722.41 | 1500 / 0 / 0 |
| Training-mean gate | 71.13% | 0 | 0 | 722.41 | 1500 / 0 / 0 |
| Quality-only learned gate | 75.53% | 133 | 67 | 1865.16 | 362 / 185 / 953 |

The quality-only gate gains 4.40 accuracy points, question-bootstrap 95% interval +2.20 to +6.60 points, while reducing output-token efficiency by 58.87% (interval −60.90% to −56.82%). This is a different tradeoff, not achievement of the efficiency objective. The matched collection's always-repair and always-deep baselines are included in results.json.

At input-token weights 0.1 and 1, the learned and mean gates still always stop. These weights are arbitrary sensitivity scenarios, not calibrated GPU exchange rates. Baseline initial input and output costs are both included consistently; rescue input sums all phases. Token efficiency is not GPU-second efficiency, and no latency/SLO or interference result is claimed.

## Prediction and headroom

Deep-repair event AUROC is 0.668; deep-damage event AUROC is 0.639. Extra deep output/input token MAE is approximately 247/252. The model has some ranking signal, but the predicted benefit is insufficient to justify cost. Short repair has only two repair events and one damage event across the entire collection; an effective repair-event predictor cannot be established from those positives, and its AUC values should not be treated as stable evidence.

The prespecified fold-rate hindsight utility reference yields +0.137% output-token efficiency by selecting five cases. A separate exact finite-table ratio optimization yields +0.145% by choosing two repairs and two deep restarts (accuracy 71.40%). With input weights 0.1 and 1, exact hindsight improvements are +0.116% and +0.012%, respectively. The exact optimizer's zero-residual condition is checked. All hindsight variants use unavailable future outcomes and are explicitly nondeployable; their values are optimistic on this realized finite table and are not bounds on new draws, new actions, or GPU cost.

## Decision

Do not invest another GPU allocation solely to tune this gate over the same two actions. The current short-repair action seldom delivers a usable change, and deep restart consumes too many tokens for its incremental quality. The measured action table itself offers very little efficiency headroom even with hindsight.

If work continues toward the original serving-aware objective, change or improve the action before increasing predictor complexity. A tightly constrained answer-first correction or an early-finalization action is a new hypothesis requiring independent evidence; neither is validated here. If the team instead wants a minimum-accuracy-constrained system, agree on that objective and budget before selecting an operating point, rather than presenting quality-only gains as compute-efficiency wins.

## Evidence and limitations

PROTOCOL.md records the evaluation choices. evaluate.py produces results.json, oof.npz and run.log; oracle.py produces finite_table_oracle.json. Source hashes are recorded. All 500 question groups remain within single outer folds, all costs are positive, and predictions are finite. No GPU or external publication was used.

Question-bootstrap intervals retain all three responses of a question but condition on fitted predictions; they omit model-refit uncertainty. The folds are new but the MATH-500 benchmark has been repeatedly explored, so this is not untouched confirmatory evaluation. Each first response has only one observed rescue realization per action; hardware, serving configuration and frozen prompts are specific to the collected runs. No inference artifact was deployed, because no useful efficiency gain was found.
