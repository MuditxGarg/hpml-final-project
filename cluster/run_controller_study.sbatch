#!/bin/bash
#SBATCH --job-name=latte-width-ablation
#SBATCH --no-requeue
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --gres=gpu:A6000:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=05:00:00
#SBATCH --signal=B:TERM@120
set -euo pipefail
python=${1:?GPU environment Python required}
runner=${2:?Frozen runner path required}
study=${3:?Study JSON required}
output=${4:?New attempt output required}
wall_seconds=${5:?Allocation budget required}
exec "$python" "$runner" run --study "$study" --out "$output" --wall-seconds "$wall_seconds"
