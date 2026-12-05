# Development-pilot transition audit

All metrics below describe the completed 50-question, one-seed pilot. They are not new evaluation results. Target and background phases are assigned at arrival; preemptions are assigned by the telemetry timestamp where their counter increment is observed. Each cell has a 60-second warm-up followed by three equal measurement phases.

| Condition | Phase | Correct within loose / targets | Background p95 (s) | Preemptions during phase | Max waiting | Max KV |
|---|---|---:|---:|---:|---:|---:|
| 1:0 | 1-light | 9/17 | 10.191 | 0 | 0 | 0.351 |
| 1:0 | 2-contended | 9/16 | 17.407 | 0 | 0 | 0.899 |
| 1:0 | 3-light | 11/17 | 11.074 | 0 | 0 | 0.637 |
| 4:0 | 1-light | 11/17 | 11.076 | 0 | 0 | 0.390 |
| 4:0 | 2-contended | 10/16 | 22.465 | 306 | 31 | 1.000 |
| 4:0 | 3-light | 12/17 | 15.275 | 83 | 6 | 1.000 |
| kv-ladder | 1-light | 13/17 | 11.099 | 0 | 0 | 0.394 |
| kv-ladder | 2-contended | 9/16 | 23.419 | 241 | 39 | 1.000 |
| kv-ladder | 3-light | 14/17 | 12.412 | 0 | 0 | 0.826 |
| mix-kv-ladder | 1-light | 14/17 | 11.388 | 0 | 0 | 0.405 |
| mix-kv-ladder | 2-contended | 7/16 | 18.732 | 0 | 0 | 0.988 |
| mix-kv-ladder | 3-light | 14/17 | 12.594 | 0 | 0 | 0.771 |
| 0:0 | 1-light | 0/0 | 10.101 | 0 | 0 | 0.335 |
| 0:0 | 2-contended | 0/0 | 15.655 | 0 | 0 | 0.769 |
| 0:0 | 3-light | 0/0 | 10.540 | 0 | 0 | 0.568 |
| 1:2048 | 1-light | 11/17 | 11.135 | 0 | 0 | 0.401 |
| 1:2048 | 2-contended | 7/16 | 18.975 | 10 | 1 | 0.982 |
| 1:2048 | 3-light | 15/17 | 12.761 | 0 | 0 | 0.718 |

The controller offered no expensive target action when its observed waiting count was already positive. Its queue and preemption bursts occurred after earlier admissions. This pilot therefore does not by itself identify a waiting-count guard as the needed intervention. The frozen follow-up tests width removal alone; feedback changes the later load trajectory, so the old controller’s 35/50 depth share is only a development-based mixture reference.

The per-phase latency target was met in every condition. Timely target quality in the contended phase was 9/16 for the controller and 9/16 for cheap; width achieved 10/16. The controller’s overall quality advantage should not be described as a demonstrated contended-phase advantage.

The [phase CSV](transition-phases.csv) preserves failure-aware p95 checks and denominators. The [signal audit](transition-signals.json) records action shares, missing/stale signals and expensive admissions while waiting. See the [main report](README.md) for paired intervals and limitations.

Transition plots:

- [1-0](figures/transition-1-0.png)
- [1-2048](figures/transition-1-2048.png)
- [4-0](figures/transition-4-0.png)
- [kv-ladder](figures/transition-kv-ladder.png)
- [mix-kv-ladder](figures/transition-mix-kv-ladder.png)
