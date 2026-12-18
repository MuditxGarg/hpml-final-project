#!/usr/bin/env bash
# CPU only, about a minute: recompute the three-seed controller comparison from the committed per-job records
# and check it against the committed table.
set -euo pipefail
cd "$(dirname "$0")/.."
RUN=docs/results/2026-11-22-controller-150q-three-seeds-4080
mkdir -p results
python tcr_pipeline_full/tcr_pipeline/15_matched_real_answers.py compare \
  --runs "$RUN/fixed" "$RUN/policies" --output results/quickstart.json > results/quickstart.log
python scripts/check_quickstart.py "$RUN/fixed-vs-policies.json" results/quickstart.json
