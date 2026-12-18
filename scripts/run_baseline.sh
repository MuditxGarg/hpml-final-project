#!/usr/bin/env bash
# Baseline: the fixed actions (N, B) = (1, 0), (4, 0) and (1, 2048). Needs the server from start_server.sh.
# Extra arguments are passed to the harness.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
matched_run baseline --actions 1:0 4:0 1:2048 "$@"
