# Reproducing the changing-load experiments

The December studies use the same matched-serving harness to compare controller policies, output caps, KV cache sizes and admission timing. Each dated report documents its workload and deadline. The initial A6000 pilot, the larger L40S studies and the offline probe evaluation use different cohorts or calibrations. [Experiment index](../README.md#latest-experiment-reports) · [Evaluation protocol](evaluation.md)

## Check the published capacity results

The final capacity study includes every measured request in `request-timing.csv.gz`. From the repository root, this standard-library Python example recomputes each interval's nearest-rank background p95 from original offer and completion times. A failed background request counts as infinite latency. The reported operating point requires all 16 intervals at a given rate and target share to pass. [Capacity results](results/2026-12-04-immediate-capacity/README.md) · [Registered design](results/2026-12-04-immediate-capacity/design.md)

```bash
python3 - <<'PY'
import csv
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path

report = Path("docs/results/2026-12-04-immediate-capacity")
deadline = json.loads((report / "protocol.json").read_text())["deadline_s"]
intervals = defaultdict(list)
with gzip.open(report / "request-timing.csv.gz", "rt", newline="") as stream:
    for row in csv.DictReader(stream):
        if row["stream"] == "background":
            key = row["load"], row["share"], row["seed"], row["phase"]
            latency = math.inf
            if row["status"] == "completed":
                latency = float(row["finished_at_s"]) - float(row["offered_at_s"])
            intervals[key].append(latency)

checks = defaultdict(list)
for (load, share, seed, phase), latencies in intervals.items():
    rank = math.ceil(0.95 * len(latencies)) - 1
    checks[load, share].append(sorted(latencies)[rank])

with (report / "conditions.csv").open(newline="") as stream:
    for row in csv.DictReader(stream):
        values = checks[row["load"], row["share"]]
        passed = sum(p95 <= deadline for p95 in values)
        assert len(values) == 16 and passed == int(row["passed"])
        assert math.isclose(max(values), float(row["max_p95_s"]))
        print(row["load"], row["share"] + "%", f"{passed}/16", f"worst {max(values):.2f} s")
PY
```

## Published evidence and raw archives

`docs/results/` contains the reports, protocols, per-condition and per-interval tables, scored target outcomes, figures and verification records. The admission-pacing and capacity reports also include compressed request timings. The run that stopped during calibration and the zero-allocation A6000 request are documented alongside the completed studies. [Calibration outcome](results/2026-12-02-controller-three-seed-replication-a6000/README.md) · [A6000 allocation](results/2026-12-03-queued-midpoint-a6000/README.md)

The original cluster workspace retains raw study directories under `evaluation-results/`. They contain the frozen inputs and source, generated answer text, server and GPU telemetry, and Slurm receipts. The model and reusable input caches live outside the repository. Historical manifests can refer to original cluster paths. Input manifests such as `SHA256.json` identify the frozen archive, including files stored only there. The final study's `raw-sources.json` identifies the raw files used per run, and `verification.json` records what the independent check recomputed. Regrading model text or checking sampled GPU counters requires access to those archives. [Evidence hashes](results/2026-12-04-immediate-capacity/raw-sources.json) · [Verification scope](results/2026-12-04-immediate-capacity/verification.json)

The December 3 studies include the exact independent checker used beside each archived `study.json`. The controller action analysis can also run on a copy of the published `targets.csv` and `result.json`. Pass their directory to `python3 cluster/analyze_controller_actions.py` to regenerate `controller-actions.json` there. [Cache and budget checker](results/2026-12-03-cache-budget-load/verify_final.py) · [Capacity and routing checker](results/2026-12-03-capacity-followup/verify_final.py) · [Action analysis](../cluster/analyze_controller_actions.py)

On the original cluster, the following regenerates the final scientific report in a new directory. It uses the archived versions of the serving and reporting code and leaves the published results available for comparison.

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

The recorded-arrival experiments freeze target assignments, invocation offsets and policy order. `cluster/prepare_queued_midpoint.py` and `cluster/pressure_workload.py` prepare the sustained-queue test. `cluster/cache_budget_sweep.py` prepares the paired cache and token-cap sweep. `cluster/admission_pacing.py` measures latency from the original offer so that waiting before dispatch counts against the deadline. `cluster/immediate_capacity.py` freezes the three reference peaks and both target shares for the final comparison. [Recorded-arrival budgets](results/2026-12-02-cap-ablation-a6000/design.md) · [Queue comparison](results/2026-12-03-queued-midpoint/design.md) · [Cache sweep](results/2026-12-03-cache-budget-load/design.md) · [Pacing design](results/2026-12-04-admission-pacing/design.md)
