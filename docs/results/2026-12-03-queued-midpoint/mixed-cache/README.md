# KV cache capacity with real target answers

The same 48 requests from the first primary panel ran with a fixed 1,536-token output budget on one L40S. The larger cache delivered 30/48 correct target answers by the 24.75-second deadline, compared with 25/48 for the original cache. Timely background deliveries changed from 532 to 891 of 1,074. Whole-server goodput changed by +69.3%.

| KV-cache tokens | Timely correct targets | Eventual correct targets | Timely background | Background p95 misses | Whole-server goodput / s | GPU joules per timely delivery | Preemptions |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 55,664 | 25/48 | 32/48 | 532/1,074 | 4/4 | 2.148 | 139.9 | 2000 |
| 111,328 | 30/48 | 30/48 | 891/1,074 | 3/4 | 3.636 | 82.9 | 0 |

| Arrival quarter | Original cache p95 (s) | Double cache p95 (s) |
|---|---:|---:|
| 1 (pressure) | 34.73 | 27.18 |
| 2 (recovery) | 34.51 | 24.69 |
| 3 (pressure) | 39.39 | 26.09 |
| 4 (recovery) | 41.56 | 25.69 |

The larger cache ran first. The two cells shared the GPU, offered arrival times, question IDs, generation seeds and background payloads. This is one trace and one cache order. Its 96 target offers repeat earlier questions and are reported separately from the 1,920 main-study offers.

[Frozen design](design.md) · [Measurements and per-question grades](result.json) · [Slurm accounting](slurm-accounting.txt)
