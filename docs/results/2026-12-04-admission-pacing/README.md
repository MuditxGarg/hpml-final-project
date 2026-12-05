# Admission pacing during sustained peaks

**Keep immediate release as the serving reference.** Neither pacing rate met the registered criteria at the 7.98 peak at either target share.

At the 7.98 peak, 1 of 64 paced background interval checks passed from the original offer. Starting the clock at dispatch would have shown 64 of 64 passing.

Four fresh panels produced 48 runs, 10,989 target offers on 1,260 distinct MATH questions, and 43,911 background offers. Timely throughput counts correct target answers and completed background requests delivered within 24.75 seconds of the original offer. The denominator includes warmup and drain. [Frozen design](design.md) · [Run assignments](protocol.json) · [GPU assignments](execution.json)

## End-to-end results

| Reference peak | Target work | Admission | Intervals passing | Worst background p95 (s) | Timely correct | Eventual correct | Timely background | Timely deliveries/s |
|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 7.50 | 10% | Immediate | 15/16 | 24.88 | 398/591 | 407/591 | 3,719/3,760 | 4.065 |
| 7.50 | 10% | 7,250 tokens/s | 13/16 | 25.49 | 382/591 | 396/591 | 3,576/3,760 | 3.910 |
| 7.50 | 10% | 6,500 tokens/s | 2/16 | 28.02 | 391/591 | 407/591 | 3,025/3,760 | 3.373 |
| 7.50 | 20% | Immediate | 14/16 | 27.11 | 781/1,185 | 807/1,185 | 3,196/3,344 | 3.924 |
| 7.50 | 20% | 7,250 tokens/s | 10/16 | 26.07 | 775/1,185 | 806/1,185 | 3,127/3,344 | 3.839 |
| 7.50 | 20% | 6,500 tokens/s | 2/16 | 28.60 | 766/1,185 | 805/1,185 | 2,609/3,344 | 3.343 |
| 7.98 | 10% | Immediate | 4/16 | 28.73 | 398/627 | 418/627 | 3,300/3,991 | 3.651 |
| 7.98 | 10% | 7,250 tokens/s | 1/16 | 29.96 | 401/627 | 423/627 | 3,037/3,991 | 3.371 |
| 7.98 | 10% | 6,500 tokens/s | 0/16 | 32.92 | 383/627 | 419/627 | 2,541/3,991 | 2.887 |
| 7.98 | 20% | Immediate | 1/16 | 29.27 | 811/1,260 | 864/1,260 | 2,866/3,542 | 3.606 |
| 7.98 | 20% | 7,250 tokens/s | 0/16 | 29.58 | 805/1,260 | 857/1,260 | 2,658/3,542 | 3.419 |
| 7.98 | 20% | 6,500 tokens/s | 0/16 | 32.60 | 779/1,260 | 855/1,260 | 2,211/3,542 | 2.926 |

![Worst original-offer background p95 and timely throughput for all twelve conditions](pacing.png)

## Matched changes from immediate release

Accuracy differences and their 95% intervals are in percentage points. The intervals resample matched questions within each of the four measured panels. The goodput range is the smallest and largest observed panel effect. Background rescues and regressions match individual offers by ID. [Panel measurements](cells.csv) · [Target grades](targets.csv)

| Peak | Target work | Admission | Timely throughput change | Panel range | Timely accuracy [95% CI] | Eventual accuracy [95% CI] | Background rescued / regressed |
|---:|---:|---|---:|---:|---:|---:|---:|
| 7.50 | 10% | 7,250 tokens/s | -3.8% | -7.5% to -0.2% | -2.7 [-4.9, -0.5] | -1.9 [-4.1, +0.3] | 4 / 147 |
| 7.50 | 10% | 6,500 tokens/s | -17.0% | -23.0% to -14.0% | -1.2 [-3.6, +1.2] | +0.0 [-2.2, +2.2] | 0 / 694 |
| 7.50 | 20% | 7,250 tokens/s | -2.2% | -5.8% to +0.5% | -0.5 [-2.1, +1.2] | -0.1 [-1.8, +1.6] | 32 / 101 |
| 7.50 | 20% | 6,500 tokens/s | -14.8% | -19.3% to -10.5% | -1.3 [-3.0, +0.4] | -0.2 [-1.9, +1.6] | 0 / 587 |
| 7.98 | 10% | 7,250 tokens/s | -7.7% | -8.8% to -5.3% | +0.5 [-1.9, +2.9] | +0.8 [-1.9, +3.5] | 8 / 271 |
| 7.98 | 10% | 6,500 tokens/s | -20.9% | -24.7% to -14.4% | -2.4 [-4.8, +0.0] | +0.2 [-2.2, +2.7] | 0 / 759 |
| 7.98 | 20% | 7,250 tokens/s | -5.2% | -7.7% to -2.7% | -0.5 [-2.1, +1.2] | -0.6 [-2.3, +1.2] | 16 / 224 |
| 7.98 | 20% | 6,500 tokens/s | -18.9% | -23.3% to -13.8% | -2.5 [-4.3, -0.9] | -0.7 [-2.4, +1.0] | 0 / 655 |

## Where requests waited

Each request stays in the 50-second interval in which it was originally offered. The dispatch-only check uses the same offers and failures and restarts the clock when a worker sends the request. An extra pass is an interval that misses the actual deadline and passes under this alternative clock. Background waiting percentiles pool the four panels. [All interval measurements](quarters.csv) · [Individual original offers and timestamps](request-timing.csv.gz)

| Peak | Target work | Admission | Upstream p95 (s) | Engine queue p95 (s) | Pressure passes | Recovery passes | Dispatch-only passes | Extra passes |
|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 7.50 | 10% | Immediate | 0.00 | 4.30 | 7/8 | 8/8 | 15/16 | 0 |
| 7.50 | 10% | 7,250 tokens/s | 3.02 | 2.26 | 5/8 | 8/8 | 16/16 | 3 |
| 7.50 | 10% | 6,500 tokens/s | 8.33 | 0.00 | 0/8 | 2/8 | 16/16 | 14 |
| 7.50 | 20% | Immediate | 0.00 | 4.43 | 6/8 | 8/8 | 14/16 | 0 |
| 7.50 | 20% | 7,250 tokens/s | 3.06 | 2.45 | 3/8 | 7/8 | 16/16 | 6 |
| 7.50 | 20% | 6,500 tokens/s | 8.44 | 0.00 | 0/8 | 2/8 | 16/16 | 14 |
| 7.98 | 10% | Immediate | 0.00 | 7.10 | 0/8 | 4/8 | 4/16 | 0 |
| 7.98 | 10% | 7,250 tokens/s | 5.73 | 3.17 | 0/8 | 1/8 | 16/16 | 15 |
| 7.98 | 10% | 6,500 tokens/s | 11.82 | 0.00 | 0/8 | 0/8 | 16/16 | 16 |
| 7.98 | 20% | Immediate | 0.00 | 7.29 | 0/8 | 1/8 | 1/16 | 0 |
| 7.98 | 20% | 7,250 tokens/s | 5.88 | 3.17 | 0/8 | 0/8 | 16/16 | 16 |
| 7.98 | 20% | 6,500 tokens/s | 11.82 | 0.00 | 0/8 | 0/8 | 16/16 | 16 |

## Scope and verification

The 7.50 and 7.98 reference peaks describe background offers before substituting real targets for a matched amount of predicted output work. The two recovery rates were 2.60 and 2.76. In each 200-second measurement the high and low periods alternated twice. All policies used Qwen3-1.7B BF16 on an L40S with 111,328 KV tokens, a single direct sample and a 2,048-token target cap. Every three-way comparison ran on one physical GPU with identical arrival times, payloads and generation seeds. Completed comparisons came from 4 Slurm allocations using 4 distinct physical devices. [Actual token shares and background rates](conditions.csv) · [Panel provenance](provenance.json)

The FIFO policies accrued one second of token credit at 7,250 or 6,500 tokens/s. They used the declared background replay length and a fixed 709.3125-token historical estimate for each target. The estimator saw no target outcomes. Production traffic with unknown background lengths, other model sizes and other arrival shapes would require separate measurement.

The raw audit reconstructed all 192 original-offer interval p95s. All 54,900 measured offers received a response. The 673 targets without a valid boxed answer counted as misses. All 144 CPU tests passed. [Independent verification](verification.json) · [Raw evidence hashes](raw-sources.json) · [CPU tests](cpu-tests.xml)

Slurm recorded 3.90 L40S GPU-hours, including 2 preempted allocations. Each finished comparison retained all three arms on the same device. [Cluster accounting](accounting.json)

## Next experiment

With immediate release at 7.50, the 10% and 20% workloads passed 15/16 and 14/16 intervals. Measure immediate-release reference peaks of 7.00 and 7.25 requests/s at both shares with the same cache, 2,048-token cap and original-offer deadline. This will narrow the range of loads that can meet the deadline across every panel.
