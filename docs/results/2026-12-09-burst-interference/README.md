# Burst interference and serving capacity

On one L40S, each of the three conditions passed 46 of 48 background latency checks at a reference peak of 5.00 requests/s. Each check covers a 50-second interval and uses the time from the original offer to completion. All three conditions exceeded the 24.75-second p95 deadline in interval 10 of excerpt 4 in both repetitions. [Registered design](design.md) · [Primary results](primary.md) · [Interval measurements](primary/intervals.csv)

| Traffic on one L40S | Worst background p95 | Timely correct MATH answers |
|---|---:|---:|
| Mixed, 2,048-token MATH cap | 45.95 s | 739/1,184 |
| Mixed, 1,536-token MATH cap | 44.90 s | 725/1,184 |
| Background alone | 39.04 s | — |

The shorter cap changed timely MATH accuracy by −1.18 percentage points (paired 95% CI −3.04 to +0.59). Removing MATH reduced latency on the worst burst, but background traffic alone still exceeded the deadline by 14.29 s. The primary audit covers 12 server starts, 25,000 measured offers and 144 interval checks. [Paired estimates](primary-decision.json) · [Run totals](primary/cells.csv) · [Request timings](primary/timings.csv.gz) · [MATH grades](primary/grades.csv.gz) · [Raw-file checksums and allocation records](primary/verification.json)

The registered follow-up replays excerpt 4 twice with one and two L40S replicas, at the same total demand and 2,048-token cap. Both GPU jobs were queued as of December 12, 2026. [Burst timeline](burst-timeline.md) · [Recalculate the primary results on CPU](../../cluster-dynamic-load.md#check-the-burst-margin-and-interference-results)
