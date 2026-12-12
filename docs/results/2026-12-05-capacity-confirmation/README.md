# L40S capacity confirmation and generation-pause replay

This study revisits two findings from the immediate-admission capacity experiment. Six server starts replay the exact workload that paused at 7.25 reference requests/s and 20% target work. Twelve further starts test 7.00 at both target shares and 7.25 at 10% across four fresh workloads. [Measurements and decisions](measurements.md) · [Registered design](design.md) · [Original capacity report](../2026-12-04-immediate-capacity/README.md)

**7.00 requests/s passed all 16 fresh intervals at each target share.** At 10% target work, the worst background p95 was 24.36 seconds, 0.39 seconds below the deadline. At 20% it was 23.94 seconds, 0.80 seconds below. At 7.25 and 10%, the worst p95 reached 25.62 seconds and three of 16 intervals missed. All three misses occurred during high load on two of the four panels. [Fresh-panel totals](conditions.csv) · [Every measured interval](quarters.csv)

In all eight matched high-load intervals at 10% target work, raising the peak from 7.00 to 7.25 increased both background p95 and engine queue-time p95. The median increases were 1.74 and 1.63 seconds, respectively. Generation continued throughout the three missed intervals. [Queue and dispatch timings](quarters.csv) · [Generation counters](generation-progress.csv)

The higher peak added 141 offers across the four panels. It delivered 13 more correct target answers on time and 15 fewer background requests on time. Whole-server timely throughput changed from 3.810 to 3.820 deliveries/s. [Condition totals](conditions.csv)

**The follow-up at 7.12 requests/s and 10% target work passed all 16 intervals**, with a worst background p95 of 23.17 seconds. Its 7.00 baseline passed all 16 with a worst p95 of 22.69 seconds. Timely throughput rose from 3.870 to 3.886 deliveries/s, and timely correct target answers totaled 381 and 380, respectively. These eight starts used new arrival and decoding seeds with the same four question pools. On four subsequent ten-minute burst excerpts at 10%, 7.00 passed 41/48 intervals and 7.12 passed 35/48. [Midpoint results](rate-refinement/README.md) · [Registered comparison](rate-refinement/design.md) · [206 CPU tests](rate-refinement/cpu-tests.xml) · [Long burst measurements](../2026-12-05-long-burst-capacity/README.md)

**All six exact replays met the background deadline in all four intervals.** Their worst p95 was 23.12 seconds, and the longest observed stretch of active requests without token progress was 2.01 seconds. All 808 background offers finished on time in each replay, compared with 464/808 in the original run. Timely correct target answers rose from 153/285 originally to 188–198/285 across the replays. [Original cell results](../2026-12-04-immediate-capacity/cells.csv) · [Replay measurements](measurements.md)

Across the three instrumented replays, the longest logged engine iteration was 23.45 milliseconds. In each 200-second measurement window, the engine's main thread spent a total of 1.1–5.8 milliseconds runnable and waiting for CPU time. [Engine and host timings](engine-host-windows.csv)

An independent check of the original incident found that a second L40S on the same host generated at least **65,754 tokens** while the affected engine's counter stayed flat. The cause of the pause in the affected engine remains open. [Concurrent GPU evidence](historical-peer.md)

The input check verified 19,064 planned offers. The four fresh panels use 1,129 distinct MATH questions drawn from the original test split. Within a panel, the three settings share a workload. There is no overlap across panels or with the earlier capacity and admission-pacing studies. Some questions appeared in the older cache and queued-budget experiments. [Verified workloads](input-check.json)

The original cluster workspace retains the frozen traces, responses, server logs and CPU samples under `evaluation-results/capacity-confirmation-20261205T211440Z/`. To reproduce the independent checks, pass its `study.json` and a new output directory to `cluster/report_capacity_confirmation.py` using the project's Python 3.12 environment. The collector regrades model responses, checks request timestamps against the frozen offers, and recomputes the interval p95s. [Analysis code](../../../cluster/report_capacity_confirmation.py) · [CPU environment](../../evaluation.md)

To repeat the GPU runs, give the preparation script a study JSON with `root` pointing to a new empty directory, `previous` to the original capacity archive, `repo` to the checkout and `assets` to the cluster model and data directory. Run its `exact` and `fresh` stages in that order. The Slurm runner takes the GPU Python executable followed by the frozen lane directories. Submit the two lanes in each registered replay pair together and each fresh panel separately. [Workload preparation](../../../cluster/capacity_confirmation.py) · [Slurm runner](../../../cluster/run_capacity_confirmation.sbatch) · [Lane order](input-check.json)

The midpoint follow-up takes a study JSON with a new `root`, the confirmation archive as `previous`, the same `assets`, and a `curated_output` directory containing its registered design. Pass it to `cluster/refine_capacity_rate.py`, run each of the four resulting pairs in one L40S allocation, then pass it to `cluster/report_rate_refinement.py`. [Midpoint design](rate-refinement/design.md)

## Check the fresh-panel decisions from Git

Run this from the report directory to recompute the background p95 from the original offer time for each of the 16 fresh intervals per setting. It uses Python's standard library.

```python
import csv
import gzip
import json
import math
from collections import defaultdict

with open("protocol.json") as stream:
    deadline = json.load(stream)["deadline_s"]
latencies = defaultdict(list)
with gzip.open("request-timing.csv.gz", "rt", newline="") as stream:
    for row in csv.DictReader(stream):
        if row["lane"].startswith("fresh-") and row["stream"] == "background":
            key = row["load"], row["share"], row["lane"], row["phase"]
            latency = math.inf
            if row["status"] == "completed":
                latency = float(row["finished_at_s"]) - float(row["offered_at_s"])
            latencies[key].append(latency)

by_setting = defaultdict(list)
for (rate, share, lane, phase), values in latencies.items():
    by_setting[rate, share].append(sorted(values)[math.ceil(0.95 * len(values)) - 1])
with open("conditions.csv", newline="") as stream:
    for row in csv.DictReader(stream):
        values = by_setting[row["load"], row["share"]]
        passed = sum(value <= deadline for value in values)
        assert len(values) == 16 and passed == int(row["fresh_passes"])
        assert math.isclose(max(values), float(row["worst_p95_s"] or "inf"))
        print(row["load"], row["share"] + "%", f"{passed}/16", f"worst {max(values):.2f} s")
```
