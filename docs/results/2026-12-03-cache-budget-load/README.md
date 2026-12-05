# KV cache and output budget across three traffic loads

**The highest tested pressure rate that met the 24.75-second latency target was 6 background requests per second.** All four configurations met the deadline in every interval at both 4.00 and 6.00 pressure-phase requests per second, with 1.38 and 2.08 requests per second during recovery, respectively. At 7.98 during pressure and 2.76 during recovery, every configuration missed at least one interval.

With a 2,048-token budget at the highest load, doubling the KV cache raised whole-server goodput from 2.06 to 3.61 timely deliveries per second (+75.3%, panel range +53.6% to +121.1%). Timely background deliveries rose from 2,011 to 3,528 of 4,296, and timely correct targets rose from 111 to 129 of 192. The larger cache passed 3/16 background intervals at this load. With a 1,536-token budget, doubling cache changed high-load goodput by +70.1%. Across all cells, preemptions fell from 23,231 to 0. The larger cache used 5.9–6.2 GiB more GPU memory. [Paired measurements](result.json) · [Independent check against raw responses](raw-validation.json)

Use 2,048 tokens as the general reference. The 1,536-token budget cleared the registered rule at low load with the larger cache and at medium load with either cache. The throughput gains in these settings were 0.08% to 0.40%. For overload, the larger cache is the stronger intervention when the extra memory is available. The next capacity measurement should test pressure rates between 6.00 and 7.98 on fresh traces, with recovery traffic scaled as in this study. [Prespecified comparisons](design.md) · [Per-condition totals](conditions.csv)

Four panels each ran at three loads on the same L40S. The study measured 48 cells, 2,304 real target offers on 192 fresh MATH questions and 38,720 synthetic background offers. Each matched configuration faced identical arrivals, prompts and generation seeds. The same questions repeated across loads. [Frozen design](design.md) · [Source and cohort](provenance.json)

## Background latency and useful throughput

The background deadline is 24.75 seconds. Each load has four 50-second measurement intervals in each of four independent panels. Goodput counts timely correct answers plus timely background deliveries per wall-second over the entire cell, including warm-up and drain.

| Pressure / recovery (offers/s) | KV tokens | Output budget | Timely correct | Eventual correct | Timely background | Goodput / s | Intervals meeting p95 | Worst p95 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 4.00 / 1.38 | 55,664 | 2,048 | 128/192 | 128/192 | 2,152/2,152 | 2.271 | 16/16 | 12.88 |
| 4.00 / 1.38 | 111,328 | 2,048 | 133/192 | 133/192 | 2,152/2,152 | 2.281 | 16/16 | 12.88 |
| 4.00 / 1.38 | 55,664 | 1,536 | 127/192 | 127/192 | 2,152/2,152 | 2.269 | 16/16 | 12.44 |
| 4.00 / 1.38 | 111,328 | 1,536 | 136/192 | 136/192 | 2,152/2,152 | 2.283 | 16/16 | 12.45 |
| 6.00 / 2.08 | 55,664 | 2,048 | 129/192 | 129/192 | 3,232/3,232 | 3.329 | 16/16 | 20.87 |
| 6.00 / 2.08 | 111,328 | 2,048 | 131/192 | 134/192 | 3,232/3,232 | 3.325 | 16/16 | 18.30 |
| 6.00 / 2.08 | 55,664 | 1,536 | 131/192 | 131/192 | 3,232/3,232 | 3.332 | 16/16 | 20.71 |
| 6.00 / 2.08 | 111,328 | 1,536 | 132/192 | 132/192 | 3,232/3,232 | 3.338 | 16/16 | 18.16 |
| 7.98 / 2.76 | 55,664 | 2,048 | 111/192 | 129/192 | 2,011/4,296 | 2.061 | 0/16 | 44.23 |
| 7.98 / 2.76 | 111,328 | 2,048 | 129/192 | 131/192 | 3,528/4,296 | 3.613 | 3/16 | 28.76 |
| 7.98 / 2.76 | 55,664 | 1,536 | 111/192 | 131/192 | 2,089/4,296 | 2.141 | 0/16 | 41.53 |
| 7.98 / 2.76 | 111,328 | 1,536 | 128/192 | 128/192 | 3,564/4,296 | 3.643 | 4/16 | 28.60 |

![Whole-server goodput and background p95 by pressure rate, cache capacity and output budget](operating-points.png)

[Printable figure](operating-points.pdf) · [All quarter latencies and queue measurements](quarters.csv) · [Target grades](targets.csv)

## Operating points

- 55,664 KV tokens and 2,048 output tokens passed every background interval at the following loads — low, medium.
- 111,328 KV tokens and 2,048 output tokens passed every background interval at the following loads — low, medium.
- 55,664 KV tokens and 1,536 output tokens passed every background interval at the following loads — low, medium.
- 111,328 KV tokens and 1,536 output tokens passed every background interval at the following loads — low, medium.

Each complete load has 16 checks. The maximum of their failure-aware p95 values determines the pass. These points apply to the measured model, hardware, target rate and square-wave workload.

## Matched differences

Changes in throughput use pooled timely deliveries and elapsed seconds within each condition. The range covers the four matched panels. Accuracy intervals use paired resampling of questions within those panels and are conditional on the observed workloads.

| Load | Change | Goodput difference | Range across panels | Timely accuracy difference (points, 95% CI) | Eventual accuracy difference (points, 95% CI) |
|---|---|---:|---:|---:|---:|
| low | Double cache at 1,536 tokens | +0.6% | -0.2% to +1.2% | +4.7 [+0.5, +8.9] | +4.7 [+0.5, +8.9] |
| low | Double cache at 2,048 tokens | +0.4% | -0.2% to +0.6% | +2.6 [-1.0, +6.2] | +2.6 [-1.0, +6.2] |
| low | 1,536 vs 2,048 at 55,664 KV tokens | -0.1% | -0.8% to +0.2% | -0.5 [-5.2, +4.2] | -0.5 [-5.2, +4.2] |
| low | 1,536 vs 2,048 at 111,328 KV tokens | +0.1% | -0.6% to +0.7% | +1.6 [-2.6, +5.7] | +1.6 [-2.6, +5.7] |
| medium | Double cache at 1,536 tokens | +0.2% | -0.1% to +0.8% | +0.5 [-3.7, +5.2] | +0.5 [-3.7, +5.2] |
| medium | Double cache at 2,048 tokens | -0.1% | -0.6% to +0.3% | +1.0 [-3.1, +5.2] | +2.6 [-1.0, +6.8] |
| medium | 1,536 vs 2,048 at 55,664 KV tokens | +0.1% | -0.3% to +0.3% | +1.0 [-3.6, +5.7] | +1.0 [-3.6, +5.7] |
| medium | 1,536 vs 2,048 at 111,328 KV tokens | +0.4% | -0.2% to +1.7% | +0.5 [-3.6, +4.7] | -1.0 [-4.7, +2.6] |
| high | Double cache at 1,536 tokens | +70.1% | +56.1% to +86.8% | +8.9 [+2.6, +15.1] | -1.6 [-6.2, +3.1] |
| high | Double cache at 2,048 tokens | +75.3% | +53.6% to +121.1% | +9.4 [+3.6, +15.1] | +1.0 [-3.1, +5.2] |
| high | 1,536 vs 2,048 at 55,664 KV tokens | +3.9% | -4.7% to +20.3% | +0.0 [-4.7, +4.7] | +1.0 [-3.6, +5.2] |
| high | 1,536 vs 2,048 at 111,328 KV tokens | +0.8% | -3.1% to +4.5% | -0.5 [-3.6, +2.6] | -1.6 [-5.2, +2.1] |

The prespecified shorter-budget rule requires all 16 background intervals to pass, higher aggregate goodput, and lower 95% bounds of at least −5 points on both timely and eventual accuracy.

The combinations clearing that rule were low load with 111,328 KV tokens, medium load with 55,664 KV tokens, medium load with 111,328 KV tokens.

The multiplicative throughput gain from doubling cache at 1,536 tokens, divided by its gain at 2,048 tokens, differed from one as follows — low +0.2%, medium +0.3%, high -2.9%.

## GPU resources and response quality

| Load | KV tokens | Output budget | Target tokens | Preemptions | Mean GPU memory (GiB) | Peak GPU memory (GiB) | GPU joules per timely delivery |
|---|---:|---:|---:|---:|---:|---:|---:|
| low | 55,664 | 2,048 | 139,644 | 0 | 10.94 | 11.09 | 121.3 |
| low | 111,328 | 2,048 | 136,702 | 0 | 16.89 | 17.04 | 121.5 |
| low | 55,664 | 1,536 | 127,030 | 0 | 10.93 | 11.05 | 121.9 |
| low | 111,328 | 1,536 | 127,093 | 0 | 16.88 | 17.00 | 121.2 |
| medium | 55,664 | 2,048 | 138,780 | 3,180 | 11.59 | 11.80 | 86.6 |
| medium | 111,328 | 2,048 | 137,435 | 0 | 17.61 | 17.89 | 86.7 |
| medium | 55,664 | 1,536 | 130,818 | 3,219 | 11.59 | 11.76 | 86.6 |
| medium | 111,328 | 1,536 | 129,741 | 0 | 17.59 | 17.82 | 86.3 |
| high | 55,664 | 2,048 | 135,832 | 8,163 | 11.79 | 11.97 | 145.4 |
| high | 111,328 | 2,048 | 134,427 | 0 | 17.95 | 18.05 | 83.2 |
| high | 55,664 | 1,536 | 130,105 | 8,669 | 11.81 | 11.96 | 140.4 |
| high | 111,328 | 1,536 | 128,617 | 0 | 17.95 | 18.05 | 82.6 |

Memory uses whole-device samples during the 200-second measured workload. Energy integrates GPU power over each cell’s full telemetry window. Preemptions use the change in the server counter. [Per-cell measurements](cells.csv) · [Condition totals](conditions.csv) · [Full estimates and by-panel differences](result.json)

Slurm recorded 3.77 GPU-hours. The CPU suite passed 133 tests. [Accounting and checks](accounting.json) · [Immutable input fingerprints](SHA256.json) · [Raw output fingerprints](measured-sources.json)
