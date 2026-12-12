# Midpoint experiment at 10% target work

Four new arrival and decoding seeds yielded **8,203 measured offers in eight L40S server starts**. The two rates used the same question pool in each pair, with 786 distinct questions across pairs. [Registered design](design.md) · [Frozen traces and orders](protocol.json) · [Independent audit](verification.json)

| Reference peak (requests/s) | Passing intervals | Worst background p95 (s) | Margin (s) | Timely correct targets | Timely deliveries/s |
|---:|---:|---:|---:|---:|---:|
| 7.00 | 16/16 | 22.69 | +2.05 | 381/552 | 3.870 |
| 7.12 | 16/16 | 23.17 | +1.58 | 380/564 | 3.886 |

Both rates passed every interval. The registered rule advances 7.12 at 10% to a longer test. The four reused question pools limit the claim to the new arrival patterns. [Condition totals](conditions.csv) · [Individual requests](request-timing.csv.gz) · [Target scores](targets.csv.gz)


The ten-second active-generation pause criterion was met in 0/8 runs. The longest observed stretch with an unchanged counter and active requests was 0.00 seconds. [Generation counters](generation-progress.csv) · [All intervals](quarters.csv) · [Individual runs](cells.csv)

Slurm recorded 0.64 L40S GPU-hours. [Job accounting](accounting.json)

The original cluster workspace retains the traces, model responses and server logs under `evaluation-results/capacity-rate-refinement-20261205T225102Z/`. [Raw-file hashes](raw-sources.json) · [Workload preparation](../../../../cluster/refine_capacity_rate.py) · [Analysis code](../../../../cluster/report_rate_refinement.py)
