# Can we spend fewer tokens on the right questions?

**No tested router met the joint quality and efficiency targets.** A router that optimized only correct answers per token improved that measure by 46.1% over direct answering on 100 separate questions. It also lost 16.69 accuracy points versus full thinking. The quality-constrained router chose full thinking every time. In the separate stopping study, server pressure changed just four of 1,152 archived exits on the scheduled questions.

These are CPU replays and question-level prediction experiments on Qwen3-1.7B. They reuse existing MATH-500 measurements. GPU time and deadlines remain live questions. [Design written before fitting](design.md) · [Routing estimates and intervals](routing.json) · [Per-question choices](routes.csv) · [Pressure audit](pressure.json)

## What can a router predict from the prompt?

We fit a ridge regression on 300 questions to predict both success and generation cost for each of five single-sample actions. Inputs were prompt length and a saved representation of the prompt before reasoning. Each test question received one budget for all 16 samples. Price selection used held-out predictions inside the training set. The primary evaluation used 100 different questions from the one-draft study's development set. We excluded that study's 100 confirmation questions from all router comparisons.

| Strategy | Accuracy | Tokens per request | Correct per 1,000 tokens | Accuracy on levels 4–5 |
|---|---:|---:|---:|---:|
| Direct, cap 2,048 | 73.88% | 676.3 | 1.092 | 63.17% |
| Think 256 | 22.56% | 266.1 | 0.848 | 11.38% |
| Think 512 | 41.31% | 522.2 | 0.791 | 24.11% |
| Think 1,024 | 63.06% | 1,010.1 | 0.624 | 50.89% |
| Full thinking | 76.44% | 1,715.9 | 0.445 | 67.86% |
| Prompt router with quality constraint | 76.44% | 1,715.9 | 0.445 | 67.86% |
| Prompt length only | 76.31% | 1,672.7 | 0.456 | 67.63% |
| Prompt router optimizing efficiency alone | 59.75% | 374.4 | 1.596 | 50.78% |
| Same action frequencies assigned at random, in expectation | 53.91% | 519.9 | 1.037 | 42.84% |

![Accuracy versus generated tokens for the learned routes, fixed actions, matched random assignment and direct-answer cap sweep](tradeoff.svg)

The green area shows point estimates within two accuracy points of full thinking and at least as efficient as direct answering. The decision also required 25% savings in **all generated tokens** versus full thinking and paired 95% lower bounds above zero for the efficiency advantage and at least −2 points for the accuracy difference. These are exploratory routing criteria. The earlier draft study's gate used thinking tokens and a separate accuracy margin.

No price in the primary router's search met the training quality constraint, so it used the full-thinking fallback. The same happened with two actions and with a guard against low predicted success at intermediate budgets. The length-only control shortened three questions and saved 2.52% of total generation. There were 56 level 4–5 questions. Difficulty was used only in the analysis.

The unconstrained router chose direct answers on 60 questions, 256 tokens on 37 and 512 on three. It saved 78.18% of generation versus full. Its advantage over the best fixed action was +0.504 correct per 1,000 tokens (95% interval +0.305 to +0.696), but the accuracy change was −16.69 points (−23.63 to −10.13). Against the random allocation at identical action frequencies, the efficiency difference was +0.559 (+0.390 to +0.739) and accuracy changed by +5.84 points (−0.16 to +11.47). The router tends to shorten expensive requests, so the same action frequencies can have different costs.

Intervals use 10,000 paired question resamples and hold fitted decisions fixed. The strongest of the five fixed budgets is reselected in every draw. For a fixed budget and equal use of all archived lanes, grouping lanes for plurality voting can only lower or tie correct answers per generated token. A correct group needs at least one correct lane, and the sum of generated tokens stays the same. This argument does not bound parallel serving throughput.

## Which questions paid for the savings?

On 31 of the 40 questions assigned a short thinking budget, **all 16 answers were wrong**. This group accounted for 412,769 of 483,110 tokens saved relative to direct answers (85.4%) and 223 of the 226 net lost correct answers. Direct answering solved 24 of these questions at least once. They included 23 level 4–5 questions. Group membership was determined after scoring.

| Route and observed outcome | Questions | Routed correct | Direct correct | Full correct |
|---|---:|---:|---:|---:|
| Direct | 60 | 855 | 855 | 894 |
| Short budget, no successes | 31 | 0 | 223 | 201 |
| Short budget, at least one success | 9 | 101 | 104 | 128 |

As an additional descriptive check after viewing the results, we tried every fixed direct cap from 1 to 2,048 on the same recorded samples. At or below 374.4 average tokens, the most accurate cap (432) reached 39.50% accuracy. Even choosing the most efficient cap in hindsight (1,042) yielded 1.167 correct per 1,000 tokens at 67.94% accuracy. The [cap replay](verify.py) follows the original [completion convention](../../../tcr_pipeline_full/tcr_pipeline/01c_compare_nothink_cap.py). It charges the generated prefix and counts an unfinished direct answer as wrong. This assumes unchanged prefixes and no forced final answer.

## Does the advantage survive different samples?

Five outer folds on the 300 fitting questions produced a similar result. Full thinking reached 77.13% and direct answering reached 71.06%. The primary prompt router again always fell back to full. The guarded, two-action and length-only variants saved 3.65%, 3.32% and 2.05% of generated tokens. The efficiency-only router reached 1.553 correct per 1,000 tokens versus 0.964 direct, but accuracy fell to 53.73% overall and 31.77% on levels 4–5. Questions with zero successes at a short budget again accounted for 85.6% of net savings versus direct.

The following diagnostic gives the selector past outcomes of each **same question**, an advantage unavailable on a new prompt. The first two columns optimize and score on the same 16 samples. The last two choose on eight samples and score on the other eight, then reverse the roles and pool. When specified, the two-point margin applies to the selection samples only.

| Hindsight action choices | Same-sample accuracy | Correct per 1,000 | Other-half accuracy | Correct per 1,000 |
|---|---:|---:|---:|---:|
| Direct or full, unconstrained | 72.29% | 0.971 | 72.21% | 0.960 |
| Direct or full, two-point margin | 75.13% | 0.952 | 73.65% | 0.940 |
| Five budgets, unconstrained | 58.17% | 1.813 | 58.63% | 1.775 |
| Five budgets, two-point margin | 75.13% | 1.445 | 72.90% | 1.436 |

The apparent 0.7% efficiency gain from a perfect direct/full choice disappeared on the other half. For five budgets, most of the efficiency gain survived, but the quality-constrained hindsight choice lost 4.23 points versus full thinking on the other half. The earlier 75.13% figure used the outcomes being scored to choose the route.

## How much of the early stopping comes from pressure?

The queued study uses a separate direct answer to check the reasoning stream. At each nonterminal checkpoint (256, 512, 1,024), the two normalized answers must agree. With agreement, the rule accepts a predicted risk of at most 0.10 at light load and 0.20 when a request is waiting. That leaves just one range of scores where pressure can matter, above 0.10 through 0.20 inclusive. The [earlier study of consecutive answers](../2026-12-16-thinking-stops/README.md) used a different source of agreement.

The audit checked all 6,400 recorded decisions against the original answer keys, grades, lengths and draft charges. The table covers the final 72 of 100 confirmation questions, the six blocks scheduled for live scoring. Each row replays the same 1,152 paths. The remaining 28 questions serve as setup and background prompts in the live design.

| Policy on the same reasoning paths | Early exits | Accuracy | Thinking tokens per request | Total generated per request |
|---|---:|---:|---:|---:|
| Full thinking | 0 | 75.09% | 1,700.92 | 1,709.61 |
| Always light | 642 | 75.35% | 1,145.59 | 1,913.28 |
| Always busy | 646 | 75.35% | 1,142.67 | 1,910.34 |

**Four exits changed, all on one question in block 3.** The busy rule stopped at 1,024 instead of 1,577, 1,934, 1,901 or 2,048. Each grade stayed the same. Moving from always light to always busy saved 2.92 thinking tokens and 2.94 generated tokens per request, or 0.15% of the light rule's generated tokens. On these paths the light/busy/light sequence reproduced the constant light decisions and busy/light/busy reproduced constant busy. Any pressure sequence on the same prefixes is bounded by the two constant rules because the acceptance sets are nested.

One uniformly drawn archived path per question would give a 75% chance of no changed exits. Only four of the affected question's 16 paths differ. This is a description of the archive. The live trial uses fresh generations, and batch composition, readout delays and the queue can change the observed paths.

On all 100 confirmation questions, the original equal-weight pressure mixture saved 30.73% of thinking tokens and changed accuracy by +0.56 points. The independent draft cost 746.95 tokens per request, bringing total generation to 1,952.07 versus 1,707.06 for full thinking, a 14.35% increase. The trial's offline gate concerns thinking tokens and accuracy. The live endpoint counts timely correct answers per whole GPU-second.

[Paired pressure results](pressure.json) · [Original confirmation summary](inputs/summary.json) · [Profile decisions](inputs/decisions.csv.gz) · [Frozen workload](inputs/live-design.json) · [Study design](design.md)

## Would requesting the draft selectively help?

On the 300 fitting questions, 2,635 of 4,800 reasoning paths have a nonterminal readout matching the independent draft. Suppose we know in advance when to request it and give every answer readout for free. A selector can either continue to full thinking without paying for the draft or return a matching readout after paying for the prefix and the independent draft. Choosing the cheaper option on every path costs at least **6,836,525 tokens**. Separately, choosing the most favorable grade on every path gets at most **3,731 correct**.

Even combining these two advantages yields just **0.546 correct per 1,000 generated tokens** versus **0.964** for one direct answer. This bound applies to the same question–draft pairings and permitted exits. A policy that returns the direct answer itself, uses different evidence or changes the generation stream needs a different analysis. The bound says nothing about the effect of parallel execution on GPU time.

## Reproduction

Use the [CPU evaluation environment](../../evaluation.md) from the repository root. The folder [inputs](inputs/) contains the original one-draft confirmation choices, summary, split, live design and retry lock. The summary came from the existing independent-draft study, outside this checkout. Its digest, question split and live design match the retry's lock. The pressure audit replays the recorded choices against this checkout's labels. Training and serving the original draft policy are separate operations.

The following checks need only Python's standard library and the repository files. The first check reconstructs the published routing results using the original reasoning and separate direct-answer samples. The second reproduces the pressure analysis. Use fresh output paths.

~~~sh
report=docs/results/2026-12-16-budget-routing
pipeline=tcr_pipeline_full/tcr_pipeline
mkdir -p evaluation-results
python "$report/verify.py"
python "$pipeline/stopping_pressure.py" --output evaluation-results/pressure.json
cmp "$report/pressure.json" evaluation-results/pressure.json
python "$report/figure.py" evaluation-results/tradeoff.svg
cmp "$report/tradeoff.svg" evaluation-results/tradeoff.svg
~~~

To refit the routes, set `PROMPT_ARCHIVE` to the December 2 [hashed feature archive](../2026-12-02-probe-evaluation/feature-manifest.json). Its [cluster location](../2026-12-02-dynamic-load-pilot-a6000/sources.json) is recorded as `feature_reference`. The layer-28 vectors came from A6000 FP16 prefill, whereas the archived output labels came from the 4080. The archive has already informed other experiments.

~~~sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python "$pipeline/budget_routing.py" --hidden "$PROMPT_ARCHIVE" --output evaluation-results/refit-routing
cmp "$report/routes.csv" evaluation-results/refit-routing/routes.csv
python -m pytest -q "$pipeline/tests/test_stopping_pressure.py" "$pipeline/tests/test_budget_routing.py"
~~~

CPU job `14456262` fit the [routers](../../../tcr_pipeline_full/tcr_pipeline/budget_routing.py). Job `14456274` performed the [pressure audit](../../../tcr_pipeline_full/tcr_pipeline/stopping_pressure.py). Jobs `14456291` and `14456298` checked the results against the original labels, including the additional direct-cap control. The regression run passed 254 tests including the ten routing cases. A separate run passed all 16 new cases including the six pressure tests, giving 260 distinct passes. The pressure tests include a synthetic complete 180-cell run. They establish analysis behavior only.

## How to interpret the live replay

Once the locked live job has completed, point `LIVE_RUN` at the directory containing its status file, summary, cell journal and all 180 cells. This command is read-only with respect to the live run.

~~~sh
python "$pipeline/stopping_pressure.py" --live "$LIVE_RUN" --output evaluation-results/pressure-live.json
~~~

The audit verifies the workload, cell hashes, measured decisions, deadline counts and registered paired comparisons. It reports throughput differences versus the fixed grid, all controls, and each constant-pressure version of the same stopping policy. Each draw resamples six entire blocks and pools timely correct answers over actual GPU-seconds, including background and drain. It also reports target tokens generated beyond the chosen prefix while the draft or readouts were pending.

Check how many **questions and blocks** contained a measured, pressure-sensitive decision. A busy stop in the risk interval would have continued under light pressure. A measured light continuation would have stopped under busy pressure. Missing pressure has a separate count. The audit only compares decisions at observed prefixes. Timings and grades under an alternative course require the actual matched control runs. The original live pass criterion remains unchanged.
