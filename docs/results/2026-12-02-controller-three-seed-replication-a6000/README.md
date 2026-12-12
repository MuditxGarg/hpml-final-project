# Three-seed replication stopped during calibration

GPU job **14226497** stopped at **05:08:49 EST on December 2, 2026**, because calibration could not establish a contended load. **No comparison cells or seed blocks ran**, so this attempt produced no new controller results. The [earlier one-seed study](../2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md) was the latest measured comparison when this attempt stopped.

All seven calibration rungs completed every measured request and were stable. The tested range was **0.452–1.957 requests/s**, with p95 latency at most **10.212 seconds** and zero waiting requests. The frozen rule requires contention evidence: p95 above the **13.230-second** tight target, or sustained waiting, while remaining stable and within the loose target. None qualified. The runner stopped without relaxing this criterion.

The finite-burst proxy used to place the ladder was 1.505 requests/s, versus 3.040 in the previous successful calibration. This placed the entire new ladder at lower loads. The reason for the lower burst proxy has not been established; it is not itself a sustained-capacity estimate. A later replication repeated the burst and used a bounded 0.5–5 requests/s sustained ladder. It established 2.5 and 4.5 requests/s using the original acceptance criteria. [Calibration diagnosis](../2026-12-02-controller-absolute-ladder-a6000/CALIBRATION.md)

[Calibration details](calibration.json), [per-rung measurements](calibration-rungs.csv), [diagnosis](diagnosis.json), [hardware](hardware.json).

Raw study evidence: `evaluation-results/controller-three-seed-replication-20261202T093446Z`. [Allocation accounting](job-accounting.json)

## Replication completion and accounting

0/3 seed blocks completed. GPU allocation: **1,903 seconds (31m 43s)**. The GPU job, CPU watchdog and CPU postprocessing job have all ended. Rate-selection failure is excluded from the frozen setup-retry allowance; no retry was submitted. The original one-seed study is retained separately.

[Final status](final-status.json), [Slurm accounting](slurm-accounting.txt), [replication input checks](replication-integrity.json), [validation](validation.json).
