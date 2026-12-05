#!/bin/bash
#SBATCH --job-name=latte-study-watchdog
#SBATCH --no-requeue
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=06:00:00
#SBATCH --signal=B:TERM@60
set -euo pipefail
python=${1:?CPU Python required}
watchdog=${2:?Frozen watchdog required}
study=${3:?Study JSON required}
exec "$python" "$watchdog" --study "$study"
