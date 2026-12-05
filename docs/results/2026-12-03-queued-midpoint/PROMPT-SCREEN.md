# Historical screen of prompt-based token budgets

A prompt-only model trained on 331 earlier questions selected which 18 of 54 questions in each held-out panel would receive a 1,536-token cap. The evaluation paired outcomes from fixed 1,536- and 2,048-token cells for 162 different questions and two serving repeats. Both the model and the uniform comparator shortened exactly one third of each batch.

| Prompt ranking versus equal-share random assignment | Difference | Paired 95% interval |
|---|---:|---:|
| Timely correct per attributed GPU-second (%) | +2.40 | [-0.58, +5.50] |
| Timely accuracy (points) | +0.10 | [-1.13, +1.44] |
| Target tokens saved (%) | +2.21 | [-0.05, +4.33] |

The ranking missed the prespecified criteria for a live test. The random comparison uses expected totals over equal-share assignments. The intervals resample questions within panels with both repeats together. Recombining fixed-cell outcomes leaves the effects on later arrivals and whole-server goodput unmeasured.

[Screen design](prompt-screen-design.md) · [Frozen assignments](prompt-assignments.json) · [Estimates](prompt-screen.json)
