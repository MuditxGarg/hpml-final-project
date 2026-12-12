#!/bin/bash
#SBATCH --job-name=latte-dynamic-pilot
#SBATCH --no-requeue
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --gres=gpu:A6000:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --signal=B:TERM@120
#SBATCH --output=latte-dynamic-%j.out
#SBATCH --error=latte-dynamic-%j.err
set -euo pipefail
assets=${1:?Usage: sbatch run_dynamic_load.sbatch ASSETS OUTPUT [runner options]}
output=${2:?Specify a new output directory}
shift 2
exec "${assets}/gpu-env/bin/python" "${SLURM_SUBMIT_DIR}/cluster/run_dynamic_load.py" \
    --assets "$assets" --output "$output" --repo "${SLURM_SUBMIT_DIR}" "$@"
