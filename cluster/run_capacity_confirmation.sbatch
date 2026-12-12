#!/bin/bash
set -euo pipefail

gpu_python=$1
shift
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
for lane in "$@"; do
    export PYTHONPATH="$lane/inputs/cluster:$lane/inputs/source"
    "$gpu_python" -B -u "$lane/inputs/cluster/admission_pacing.py" run "$lane/study.json"
done
