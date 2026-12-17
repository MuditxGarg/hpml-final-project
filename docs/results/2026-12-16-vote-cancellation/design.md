# Can an unfinished vote still change the answer?

The earlier controller studies compared one direct sample, four parallel direct samples and one deep sample. The four-sample arm waited for all four completions. This exploratory CPU analysis asks how much work it could avoid without changing a single voted answer on the archived generations. It does not alter the registered pressure study or require any new generations.

## Population and estimands

Use only the 400 development questions from the [existing split](../2026-12-16-budget-routing/inputs/split.json). Keep the 100 independent-draft confirmation questions excluded. Take the 16 corrected direct samples per question at the 2,048-token cap. Average over the 43,680 ordered draws of four distinct lanes per question, with equal weight per question. The enumeration removes variation from selecting subsets and breaking ties. It does not increase the number of independent questions.

Vote for the most frequent nonempty normalized key. Break ties by earliest **sample index** and return the original answer at that index. A capped or empty result consumes tokens and abstains. If all abstain the request fails. For an unfinished vote, consider every possible completion of the pending lanes including abstentions, ties with existing answers and new keys. A stop is certified only if all completions select the same original lane. This is stricter than merely guaranteeing the same normalized key.

Assume one new output token per active lane per decode round with synchronous starts within a batch. Process simultaneous completions together. Count all generated tokens up to cancellation, including partial work. Count decode rounds until the chosen answer can be returned. These are idealized work and latency proxies. They exclude prefill, network and scheduling and assume cancellation does not affect the realized samples. Do not infer GPU-seconds or service deadlines from these quantities.

## Policies and controls

- Primary policy starts all four direct requests together. At the first certified winner, return that answer and cancel unfinished lanes. Also charge 32 and 128 extra decode rounds to each canceled lane, capped by its remaining work, as cancellation-delay sensitivities.
- Compare launching two at a time with a decision after the first complete pair, and one at a time with a decision after each sample. The two-at-a-time policy completes each pair in full. Serial rounds add across batches.
- For a less conservative sensitivity, return the current plurality as soon as any nonempty key has two votes in parallel. At simultaneous completions apply the usual tie rule. Otherwise wait for all four. Count changes in the returned lane, lost correct answers and recovered answers.
- Compare fixed widths one, two, three and four from the same draws. Compare accuracy at the measured mean output cost with the best random mixture of the original 25 fixed actions, direct caps of 512, 1,024 and 1,536, and three direct samples. Re-optimize within each bootstrap draw. Also compare correct per thousand generated tokens with the best original fixed action.

## Checks and interpretation

Use 10,000 paired question bootstrap resamples, seed 20270101. Report point estimates and pointwise 95% intervals. Require zero changed representative lanes for each certified policy. Check the four-vote expectation independently against the [subset calculation](../2026-12-16-allocation/README.md). The practical screen for parallel cancellation is at least 25% less **total generated work than waiting for four**, equal answers, and a positive lower bound on accuracy advantage at equal cost. Report the separate efficiency comparison even if this screen fails. This threshold concerns direct sampling and is separate from the thinking-token target.

Where archived live records contain all four individual direct completion clocks and keys, inspect the first time the full winner was certain on the recorded clock. Restrict to the same eligible IDs, complete transport and intact per-lane records. Report the available coverage and potential reduction in waiting. Keep the original clocks and never substitute a shortened queue into a throughput score. The existing measurements provide no evidence about changes to future generations after canceling other lanes.
