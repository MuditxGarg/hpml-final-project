# A100 results when the background load rises

The frozen `kv-switch` answered 535 of 750 offered questions correctly within 19.1456 seconds. One direct answer, the best fixed action, delivered 533. The paired difference was **+0.27 percentage points (95% CI −3.20 to +3.47)**. The switch beat each of the two more expensive fixed actions on this workload. The direct action delivered 5.28 timely correct answers per attributed GPU-second, compared with 3.18 for the switch. [Public W&B summary](https://wandb.ai/hpml-final-project-team24/latte/runs/df3da7ef5ee012a0) · [Offline reconstruction](analysis.json)

| Action | Timely correct / 750 | Switch minus action, percentage points (paired 95% CI) | Timely correct / attributed GPU-s |
|---|---:|---:|---:|
| One direct answer | 533 | +0.27 (−3.20, +3.47) | 5.28 |
| Four direct samples | 491 | +5.87 (+2.27, +9.33) | 1.32 |
| One deep answer | 346 | +25.20 (+21.60, +29.07) | 1.49 |
| `kv-switch` | 535 | — | 3.18 |
| `kv-ladder` | 537 | — | 2.43 |

Each of five serving seeds replayed the same 150 MATH questions on an A100 SXM4 40 GB with Qwen3-1.7B BF16 and 55,664 KV tokens. Each block included the three fixed actions, both KV policies and a background-only control. Seed 20261801 has an additional control after resume. Following a 60-second warmup, the rate was 3.964 background requests/s for 205 seconds and 7.318 requests/s for 204.94 seconds. The original grader paired by question and kept all five repetitions together in each of 2,000 bootstrap draws. Attributed GPU time assigns each target a share of cell wall time proportional to its generated tokens. [Source scores, settings and telemetry](evidence.zip)

## Where the two-answer difference came from

| Offered phase | Offers per action | Switch timely correct | Direct timely correct | Switch correct but late | Direct correct but late |
|---|---:|---:|---:|---:|---:|
| Light | 375 | 291 | 275 | 1 | 0 |
| Contended | 375 | 244 | 258 | 14 | 3 |

The light phase gained 16 timely correct answers. The contended phase lost 14. The best fixed action chosen separately in hindsight for each phase would yield 548/750, 15 more than direct (+2.00 points). This combines rows from different runs. On the live switch, 11,470 of 11,521 measured background offers completed within the loose deadline, compared with 11,521 for direct. All cells had power measurements within the original 10% tolerance. [Scores and phase totals](analysis.json)

After the rate rose, the switch cells' instantaneous KV readings first reached 0.4838 after 0–5 seconds. Their reconstructed 60-second means first reached it after **18, 19, 12, 8 and 22 seconds** in seed order. This measures signal response at one-second resolution. Attributing an individual late answer to a depth choice requires the original per-offer decisions and timestamps. The public upload includes per-second load gauges and scored totals. It covers only the light-first order. [Cell telemetry](evidence.zip) · [Tracking field definitions](../../../tcr_pipeline_full/tcr_pipeline/experiment_tracking.py)

Aligning the telemetry with the target schedule puts 29–30 of 110 first-minute offers below the depth cutoff, with zero of 265 later offers below it. [First-minute analysis and request-log availability](first-minute.md)

## Reproduce on CPU

The archive contains the original three W&B tables with their published SHA-256 hashes, scored cell counters for all 31 cells, the run configuration and KV histories for the direct and switch cells. The W&B uploader for seed 20261804's fixed-depth cell is marked `crashed`. Its counters cover all 150 offers. Summing the cells reproduces the published counts and efficiencies for every measured action.

```sh
dir=docs/results/2026-12-02-a100-switching-load
python cluster/analyze_archived_a100_switching.py "$dir/evidence.zip" --output /tmp/a100-square-analysis.json
cmp /tmp/a100-square-analysis.json "$dir/analysis.json"
```

The reconstruction uses Python 3.10 or later and the standard library. The `--fetch` option downloads the same public records into a new archive. The recorded serving commit is `976a191ea78e7dead718442eddde35ff91397d83`. The dataset and target deadline match the earlier A100 fixed-rate comparison. [Earlier A100 comparison](../2026-12-02-controller-v3-a100/INTERPRETATION.md)
