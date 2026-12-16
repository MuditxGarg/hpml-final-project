# How much can a single reasoning stream save?

[Agreement filtering](../2026-12-16-thinking-stops/README.md) and [an independent draft](../2026-12-16-budget-routing/README.md) each cost too much to beat direct answering in correct answers per generated token on their archived paths. This exploratory CPU study removes both restrictions. The previous results and budget-level statistics are known. These comparisons are fixed before computing the new bounds. They use only the 400 development questions in the [draft split](../2026-12-16-budget-routing/inputs/split.json). The other 100 questions remain excluded. No study here changes the pending live test.

## Counterfactual exits

Each of the 6,400 reasoning paths supplies a natural or capped final answer and up to three earlier readouts at 256, 512 and 1,024 thinking tokens. Allow an early return only strictly before the reasoning ends and with a nonempty normalized answer. There is no vote, no independent draft, no agreement requirement and no option to drop a request. The reference direct answer is an independent generation capped at 2,048 tokens. The direct and full baselines are scored on the same questions, with all lanes and failures included.

Use all seven nonempty schedules of those three readouts. For a specified schedule, charge the shared thinking prefix and every readout that would actually have been requested up to the exit or fallback, including failed and empty probes. Reuse the answer on stopping. Also give a favorable bound permitting the selector to skip all unused probes, including on fallback. This bound applies to any schedule on those three checkpoints. Count no prefill, cancellation, or scheduling costs.

## Bounds fixed before scoring

For each schedule and the free choice of probes, compare the following classes.

1. Every early answer must be correct. All mistakes are at full depth. This benchmark gives a perfect detector of correct answers every opportunity to help.
2. No correct full answer may become wrong. The selector may return a wrong early answer if the eventual answer is also wrong.
3. Any available early answer is allowed. Require total accuracy no more than two percentage points below full thinking, rounding up to an integer number of correct answers.

For each class require the same overall accuracy floor. Compute the highest attainable correct answers per 1,000 **generated** tokens and the minimum generated cost at or above the floor. Report the corresponding thinking savings, all output costs, early mistakes, gained answers, and lost answers. These are finite-sample optima with hindsight. They use future grades and lengths for a mathematical bound, never as model inputs. They carry no generalization claim. The primary question is whether even the first class can match direct answering on the broader token metric. The original live criterion is correct and on time per whole GPU-second, a different quantity.

For the unrestricted selector, bound how many wrong early returns are necessary to strictly beat the direct rate. Maximize correct count minus the direct rate times token cost while forbidding wrong early returns. For each path, calculate how much the objective could increase if one wrong early return were allowed. Take the largest positive increases first. This gives an exact minimum without an accuracy constraint and a necessary lower bound with it. Check the quality and savings of the witness. Compare with a stronger direct reference chosen in hindsight over every integer cap from 1 to 2,048. A cap charges the shorter of sample length and cap and counts an unfinished response as wrong.

## Decision

If even the optimistic unconstrained-probe class misses the reference, reject a further GPU search over these exits for that token objective. If only a selector that returns wrong answers early could win, distinguish savings on still-wrong paths from damage to correct answers. In either case, a cheaper way to improve the original quality/savings tradeoff can still be worth a CPU test. Any usable stopping rule must see only the prompt and the currently available readouts, pay their cost, keep test questions separate throughout calibration, and report both lost and gained answers. No simulated deadline win counts as a live result.
