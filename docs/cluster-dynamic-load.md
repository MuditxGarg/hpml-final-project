# Reproducing the changing-load experiments

The December studies use the same matched-serving harness to compare controller policies, output caps, KV cache sizes and admission timing. Each dated report documents its workload and deadline. The initial A6000 pilot, the larger L40S studies and the offline probe evaluation use different cohorts or calibrations. [Experiment index](../README.md#latest-experiment-reports) · [Evaluation protocol](evaluation.md)

## Check the published capacity results

The original sweep, midpoint study and December 5–6 ten-minute studies include every measured request in `request-timing.csv.gz`. Run the example below from the repository root to check the original sweep. Pass the midpoint or either ten-minute study directory after the dash in `python3 -` to check that study instead. Each uses nearest-rank background p95 from original offer and completion times, counts failed requests as infinite latency and requires every interval to pass. The square-wave studies have 16 intervals per setting. The ten-minute studies below have 48 per setting and repetition. [Original capacity sweep](results/2026-12-04-immediate-capacity/README.md) · [Four fresh panels](results/2026-12-05-capacity-confirmation/README.md#check-the-fresh-panel-decisions-from-git) · [Midpoint study](results/2026-12-05-capacity-confirmation/rate-refinement/README.md) · [7.00 and 7.12 burst comparison](results/2026-12-05-long-burst-capacity/README.md) · [Lower-rate repetitions](results/2026-12-06-lower-burst-capacity/README.md)

```bash
python3 - <<'PY'
import csv
import gzip
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

def setting(row):
    return row["load"], row.get("share", "10"), row.get("family", ""), row.get("repetition", "")

report = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/results/2026-12-04-immediate-capacity")
deadline = json.loads((report / "protocol.json").read_text())["deadline_s"]
intervals = defaultdict(list)
with gzip.open(report / "request-timing.csv.gz", "rt", newline="") as stream:
    for row in csv.DictReader(stream):
        if row["stream"] == "background":
            key = setting(row), row["seed"], row["phase"]
            latency = math.inf
            if row["status"] == "completed":
                latency = float(row["finished_at_s"]) - float(row["offered_at_s"])
            intervals[key].append(latency)

checks = defaultdict(list)
for (condition, seed, phase), latencies in intervals.items():
    rank = math.ceil(0.95 * len(latencies)) - 1
    checks[condition].append(sorted(latencies)[rank])

with (report / "conditions.csv").open(newline="") as stream:
    for row in csv.DictReader(stream):
        condition = setting(row)
        values = checks[condition]
        passed = sum(p95 <= deadline for p95 in values)
        expected = int(row.get("intervals", row.get("quarters", 16)))
        assert len(values) == expected and passed == int(row["passed"])
        worst = row.get("max_p95_s", row.get("worst_p95_s"))
        assert math.isclose(max(values), float(worst or "inf"))
        load, share, family, repetition = condition
        labels = [load, share + "%"]
        if family:
            labels.extend([family, "repeat " + repetition])
        print(*labels, f"{passed}/{expected}", f"worst {max(values):.2f} s")
PY
```

## Check the burst margin and interference results

Run this from the repository root with standard Python. It reconstructs all 144 background p95s in each study from individual request timestamps and checks them against the published interval tables. Each setting covers two ten-minute excerpts replayed twice. The interference data cover the primary stage. [Burst margin results](results/2026-12-07-burst-margin/README.md) · [Interference results](results/2026-12-09-burst-interference/README.md)

```bash
python3 - <<'PY'
import csv
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path

for study, subdir, run, setting in [
    ("2026-12-07-burst-margin", "", "lane", "load"),
    ("2026-12-09-burst-interference", "primary", "group", "arm"),
]:
    report = Path("docs/results") / study
    data = report / subdir
    deadline = json.loads((report / "protocol.json").read_text())["deadline_s"]
    latencies = defaultdict(list)
    with gzip.open(data / "timings.csv.gz", "rt", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["stream"] == "background":
                latency = math.inf
                if row["status"] == "completed":
                    latency = float(row["finished_at_s"]) - float(row["offered_at_s"])
                latencies[row[run], row[setting], row["phase"]].append(latency)

    by_setting = defaultdict(list)
    with (data / "intervals.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            values = sorted(latencies.pop((row[run], row[setting], row["phase"])))
            p95 = values[math.ceil(0.95 * len(values)) - 1]
            assert math.isclose(p95, float(row["unconditional_p95_s"] or "inf"))
            assert (p95 <= deadline) == (row["meets_loose"] == "True")
            by_setting[row[setting]].append(p95)
    assert not latencies
    for name, values in sorted(by_setting.items()):
        passed = sum(p95 <= deadline for p95 in values)
        print(study, name, f"{passed}/{len(values)}", f"worst {max(values):.2f} s")
PY
```

## Published evidence and raw archives

`docs/results/` contains the reports, protocols, per-condition and per-interval tables, scored target outcomes, figures and verification records. The admission-pacing and capacity reports also include compressed request timings. The run that stopped during calibration and the zero-allocation A6000 request are documented alongside the completed studies. [Calibration outcome](results/2026-12-02-controller-three-seed-replication-a6000/README.md) · [A6000 allocation](results/2026-12-03-queued-midpoint-a6000/README.md)

The original cluster workspace retains raw study directories under `evaluation-results/`. They contain the frozen inputs and source, generated answer text, server and GPU telemetry, and Slurm receipts. The model and reusable input caches live outside the repository. Historical manifests can refer to original cluster paths. Input manifests such as `SHA256.json` identify the frozen archive, including files stored only there. The square-wave reports list the raw files in `raw-sources.json`. The long burst report includes those hashes with its per-pair checks in `verification.json`. Regrading model text or checking sampled GPU counters requires access to those archives. [Evidence hashes](results/2026-12-04-immediate-capacity/raw-sources.json) · [Verification scope](results/2026-12-04-immediate-capacity/verification.json)

The December 3 studies include the exact independent checker used beside each archived `study.json`. The controller action analysis can also run on a copy of the published `targets.csv` and `result.json`. Pass their directory to `python3 cluster/analyze_controller_actions.py` to regenerate `controller-actions.json` there. [Cache and budget checker](results/2026-12-03-cache-budget-load/verify_final.py) · [Capacity and routing checker](results/2026-12-03-capacity-followup/verify_final.py) · [Action analysis](../cluster/analyze_controller_actions.py)

On the original cluster, the following regenerates the December 4 capacity report in a new directory using the archived serving and reporting code.

```bash
study_dir=evaluation-results/immediate-capacity-20261204T182937Z
scratch=$(mktemp -d)
.venv/bin/python - "$study_dir/study.json" "$scratch" <<'PY'
import json
import sys
from pathlib import Path

study = json.loads(Path(sys.argv[1]).read_text())
scratch = Path(sys.argv[2]).resolve()
study["curated_output"] = str(scratch / "results")
(scratch / "study.json").write_text(json.dumps(study))
PY
PYTHONPATH="$study_dir/reporting:$study_dir/inputs/cluster:$study_dir/inputs/source" \
    .venv/bin/python -B "$study_dir/reporting/finish.py" "$scratch/study.json"
```

## Running serving experiments

The CPU environment and test commands are in the evaluation guide. The GPU runner needs an allocated device, vLLM 0.32.0 with BF16 support, the pinned Qwen3-1.7B checkpoint and tokenizer, and the study's data. The original changing-load pilot expects an assets directory with `gpu-env/`, `hf-cache/` and `math500.json`. Its model revision is `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`. The supplied batch settings target Columbia's Insomnia cluster. Use the appropriate account, partition and GPU type for your allocation. [CPU setup](evaluation.md) · [Matched serving](matched-serving.md)

```bash
sbatch cluster/run_dynamic_load.sbatch /path/to/assets /path/to/new-run
```

The pilot runs background-only calibration and replays step changes on one GPU. The width ablation uses the same 75 questions across matched policies and a load-blind control. `cluster/controller_study.py` prepares and runs these blocks. Its CPU collector, `cluster/controller_report.py`, scores complete blocks and records partial allocations separately. [Pilot measurements](results/2026-12-02-dynamic-load-pilot-a6000/README.md) · [Width ablation](results/2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md) · [Three-seed replication](results/2026-12-02-controller-absolute-ladder-a6000/README.md)

The recorded-arrival experiments freeze target assignments, invocation offsets and policy order. `cluster/prepare_queued_midpoint.py` and `cluster/pressure_workload.py` prepare the sustained-queue test. `cluster/cache_budget_sweep.py` prepares the paired cache and token-cap sweep. `cluster/admission_pacing.py` measures latency from the original offer so that waiting before dispatch counts against the deadline. `cluster/immediate_capacity.py` freezes the three reference peaks and both target shares for the original capacity comparison. [Recorded-arrival budgets](results/2026-12-02-cap-ablation-a6000/design.md) · [Queue comparison](results/2026-12-03-queued-midpoint/design.md) · [Cache sweep](results/2026-12-03-cache-budget-load/design.md) · [Pacing design](results/2026-12-04-admission-pacing/design.md)

For the ten-minute burst experiment, use a study JSON with a new `root`, the midpoint archive as `previous`, the cluster `assets` path, and a `curated_output` directory containing the registered design. Place the pinned BurstGPT CSV at `root/downloads/burstgpt-1.csv`. Run `cluster/long_burst_capacity.py` on the study JSON, then run `cluster/verify_long_burst_inputs.py` with the same JSON and `root/input-check.json` as its output. The batch runner takes the GPU Python executable and one frozen pair directory per L40S allocation. Each pair starts two independent servers. After the jobs complete, pass the study JSON to `cluster/report_long_burst_capacity.py`. The within-interval timing control uses the same runner and its own `prepare` and `finish` stages. [Source checksum and window selection](results/2026-12-05-long-burst-capacity/protocol.json) · [Batch runner](../cluster/run_capacity_confirmation.sbatch) · [Timing control](../cluster/burst_timing_control.py)

The sliding-window analysis runs on CPU using the published files. Run `python3 cluster/analyze_burst_windows.py docs/results/2026-12-05-long-burst-capacity /path/to/output` from the repository root. It checks each registered interval and writes the results for every whole-second start. [Window totals](results/2026-12-05-long-burst-capacity/window-sensitivity.csv) · [Interpretation](results/2026-12-05-long-burst-capacity/INTERPRETATION.md)

For the lower-rate repetitions, use the same study JSON fields with the long burst archive as `previous`. Run `cluster/lower_burst_capacity.py` followed by `cluster/verify_lower_burst_inputs.py` on the new study JSON. Submit each original pair directory once to the batch runner. Pass `screen` and the study JSON to `cluster/report_lower_burst_capacity.py` to determine which rates advance. For each new excerpt, give the batch runner the eligible rate directories in the registered order. After the CPU suite has written `root/cpu-tests.xml` and the GPU jobs have completed, use the report's `final` stage to audit and publish the results. [Lower-rate design](results/2026-12-06-lower-burst-capacity/design.md) · [Study inputs](results/2026-12-06-lower-burst-capacity/protocol.json)

The burst margin study thins the two difficult held-out workloads to 5.50 and 5.00 reference requests/s while preserving the timestamps of retained requests. Its Slurm runner selects each follow-up from the preceding audit. [Margin workload preparation](../cluster/burst_margin.py) · [Stage runner](../cluster/run_burst_margin.py) · [Decision record](results/2026-12-07-burst-margin/decision.json)

The interference study reuses those archived 5.00 workloads. Its preparation script freezes both MATH caps and the background-only control before serving. The selected capacity comparison alternates requests between two independent replicas and charges both GPUs for the active serving time. Replaying the GPU jobs requires the parent study's frozen inputs. [Interference workload preparation](../cluster/burst_interference.py) · [Serving code](../cluster/serve_burst_interference.py) · [Stage runner](../cluster/run_burst_interference.py) · [Registered protocol](results/2026-12-09-burst-interference/protocol.json)
