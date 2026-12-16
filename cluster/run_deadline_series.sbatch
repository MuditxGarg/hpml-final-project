#!/bin/bash
#SBATCH --job-name=latte-deadline
#SBATCH --no-requeue
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --constraint=A6000
#SBATCH --signal=B:TERM@120
#SBATCH --output=latte-deadline-%j.out
#SBATCH --error=latte-deadline-%j.err
set -euo pipefail
remote_root="${SLURM_SUBMIT_DIR}"
local_root="/tmp/latte-deadline-${USER}-${SLURM_JOB_ID}"
result_root="${remote_root}/results/job-${SLURM_JOB_ID}"
mkdir -p "${local_root}" "${result_root}"
start_epoch=$(date +%s)
cache_root="/insomnia001/depts/edu/users/ps3558/latte-real-load-retry-20261112"
server_pid=''
function save_results() {
    status=$?
    trap - EXIT TERM INT
    if [ -n "${server_pid}" ]; then kill "${server_pid}" 2>/dev/null || true; fi
    if [ -d "${local_root}/run" ]; then cp -r "${local_root}/run/." "${result_root}/"; fi
    for name in server.log install.log hardware.txt environment.txt server_command.txt; do
        if [ -f "${local_root}/${name}" ]; then cp "${local_root}/${name}" "${result_root}/"; fi
    done
    printf 'JOB_EXIT %s status=%s\n' "$(date -Is)" "${status}"
    exit "${status}"
}
trap save_results EXIT
trap 'exit 143' TERM INT
cp -r "${remote_root}/repo" "${remote_root}/input.json" "${local_root}/"
cd "${local_root}"
module load anaconda/2023.09
export OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
export HF_HOME="${local_root}/hf-cache"
export PIP_NO_CACHE_DIR=1
nvidia-smi > "${result_root}/hardware.txt"
nvidia-smi --query-gpu=uuid,name,driver_version --format=csv >> "${result_root}/hardware.txt"
if ! nvidia-smi --query-gpu=name --format=csv,noheader | grep -q "RTX A6000"; then
    echo "Expected RTX A6000; refusing hardware change" >&2
    exit 1
fi
python -m venv .venv
.venv/bin/python -m pip install --no-index --find-links "${cache_root}/wheelhouse" uv > "${result_root}/install.log" 2>&1
export UV_CACHE_DIR="${local_root}/uv-cache"
export UV_OFFLINE=1 HF_HUB_OFFLINE=1
.venv/bin/uv pip install --python .venv/bin/python --no-index \
    --find-links "${cache_root}/wheelhouse" \
    -r "${cache_root}/requirements-offline.lock" >> "${result_root}/install.log" 2>&1
.venv/bin/uv pip check --python .venv/bin/python >> "${result_root}/install.log" 2>&1
model_snapshot="${HF_HOME}/hub/models--Qwen--Qwen3-1.7B/snapshots/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
mkdir -p "${model_snapshot}"
cp -r "${cache_root}/model/." "${model_snapshot}/"
.venv/bin/python -m pip freeze > "${result_root}/environment.txt"
export PATH="${local_root}/.venv/bin:${PATH}"
server_args=(vllm serve Qwen/Qwen3-1.7B --revision 70d244cc86ccca08cf5af4e1e306ecf908b1ad5e --tokenizer-revision 70d244cc86ccca08cf5af4e1e306ecf908b1ad5e --dtype half --max-model-len 8192 --max-num-seqs 64 --gpu-memory-utilization .70 --served-model-name m --host 127.0.0.1 --port 8001 --no-enable-prefix-caching)
printf '%q ' "${server_args[@]}" > "${result_root}/server_command.txt"
"${server_args[@]}" > "${result_root}/server.log" 2>&1 &
server_pid=$!
export LATTE_SERVER_PID="${server_pid}"
export LATTE_SESSION_DEADLINE_EPOCH=$((start_epoch+6900))
python - <<'PY'
import os,time,urllib.request
limit=min(time.time()+900,int(os.environ['LATTE_SESSION_DEADLINE_EPOCH'])-900)
while time.time()<limit:
    try: os.kill(int(os.environ['LATTE_SERVER_PID']),0)
    except ProcessLookupError: raise SystemExit('Model server exited; see server.log')
    try:
        with urllib.request.urlopen('http://127.0.0.1:8001/health',timeout=2) as r:
            if r.status==200: break
    except Exception: time.sleep(2)
else: raise SystemExit('Server not ready within setup budget')
PY
python repo/cluster/deadline_series.py --input input.json --out "${result_root}/collection" --url http://127.0.0.1:8001 --deadline-epoch "${LATTE_SESSION_DEADLINE_EPOCH}" --stage "$1" --mode "$2"
