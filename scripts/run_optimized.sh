#!/usr/bin/env bash
# Optimized: per-request action selection from the server's load, on the same questions and seeds as the baseline.
# POLICIES must hold thresholds frozen for this machine (configs/README.md).
set -euo pipefail
cd "$(dirname "$0")/.."
POLICIES=$(realpath "${POLICIES:-configs/policies-kv-switch-a100.json}")
source scripts/common.sh
matched_run optimized --actions --policies "$POLICIES" "$@"
