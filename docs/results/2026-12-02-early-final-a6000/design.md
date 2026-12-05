# Early final answers under changing load

The earlier 50-question development pilot generated 41,529 tokens in its fixed cheap cell. Sixteen responses used at least 1,024 tokens. The tokens beyond that point accounted for 11,048 tokens (26.6% of the total), and two of those sixteen responses delivered a correct answer before the deadline. These observations motivated a separate serving experiment.

Use one non-thinking sample per question. The standard path allows up to 2,048 tokens. The candidate allows 1,024 tokens initially. If it reaches the limit without a usable boxed answer, append a final-answer cue to the retained token IDs and request up to 48 greedy tokens. Both requests share one observation deadline. Charge the tokens from both requests. Keep unanswered, late and transport-failed targets in the denominator.

## Conditions

| Condition | Decision at target arrival |
|---|---|
| Background control | Replay the same background arrivals with no target requests. |
| Standard cheap | Use the standard path for every target. |
| Fixed early final | Make the candidate available for every target. Its second stage runs only when the initial response needs it. |
| Load-aware early final | Use the standard path with a fresh KV reading below 0.5 and zero waiting requests. Otherwise use the candidate. The freshness limit is five seconds. |
| Load-blind mixture | Choose the candidate with probability 0.44 using a deterministic hash of policy, serving seed and question. This share comes from the 33 of 75 high-load arrivals in the earlier two-action study. Report realized shares for both policies. |

Draw 50 questions, proportionally by MATH level with cohort seed 20261207, from the 375 IDs outside the earlier 50-question pilot and the 75-question replication. Freeze two new serving seeds (20261208 and 20261209). Each seed uses one matched arrival trace, a 60-second warm-up and eight alternating light/contended measurement phases. MATH-500 has been explored previously. This is a pilot on a disjoint live cohort.

Use one A6000 and a separate server. Measure fresh idle latency and sustained background rates at 1, 1.5, 2, 3, 3.5, 4, 4.5 and 5 requests/s, with the existing stability, delivery and contention criteria. The paired primary comparison within this pilot is **fixed early final minus standard cheap** in correct on-time answers per generated-token-attributed GPU-second. Report raw timely counts and their paired fraction difference, eventual correctness, missing answers, generated tokens, triggered second stages and their correctness, whole-cell goodput, power flags and failure-aware background p95 in each arrival phase. Report the load-aware condition against both fixed conditions and the mixture as pointwise secondary comparisons.

Use 2,000 paired question-bootstrap draws and keep the two serving repeats of each question together. For a recommendation to switch defaults, require a positive lower 95% efficiency bound, a timely-correct fraction difference with lower 95% bound at least −0.05, all candidate background phases within the loose target and clean power checks. The five-point quality guard is a research assumption. Record efficiency/quality tradeoffs even when this small pilot cannot resolve the guard.

Request up to 110 GPU minutes after the primary GPU job releases its allocation. Admit complete five-cell blocks based on time remaining. The latest planned start is 18:22 UTC and the result window ends at 19:41:40 UTC on December 2. Keep this experiment and its calibration separate from the primary controller replication.
