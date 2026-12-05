#!/bin/bash
# One GPU session of a calibration or a matched run on Insomnia. Submit repeatedly with the same LATTE_OUT:
# the first session starts the run, later sessions resume it at the next unfinished cell. See docs/cluster-runs.md.
#
#   sbatch --export=ALL,LATTE_ROOT=/insomnia001/depts/edu/users/$USER/latte,LATTE_TASK=matched,\
#          LATTE_OUT=runs/NAME,LATTE_ARGS_FILE=args/NAME.args cluster/latte_job.sbatch
#
# LATTE_ROOT holds wheelhouse/ (pinned wheels), model/ (Qwen3-1.7B files at the pinned revision), repo/ (a clean
# checkout at the run's commit), and the inputs named in the arguments file (one argument per line).
# Optional: LATTE_KV_BYTES pins the KV cache by bytes, LATTE_EXPECT_KV refuses a server with another KV size.
# Optional: LATTE_MODEL (default Qwen/Qwen3-1.7B), LATTE_REVISION (default its pinned revision) and LATTE_MODEL_DIR
# (default LATTE_ROOT/model) select another model prepared by prepare_root.sbatch with the same variables.
#SBATCH --job-name=latte
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --gres=gpu:A6000:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=12:00:00
#SBATCH --signal=B:TERM@180
#SBATCH --no-requeue
#SBATCH --output=latte-%j.out
set -euo pipefail
: "${LATTE_ROOT:?}" "${LATTE_TASK:?}" "${LATTE_OUT:?}"
MODEL=${LATTE_MODEL:-Qwen/Qwen3-1.7B}
REVISION=${LATTE_REVISION:-70d244cc86ccca08cf5af4e1e306ecf908b1ad5e}
MODEL_DIR=${LATTE_MODEL_DIR:-${LATTE_ROOT}/model}
MODEL_CACHE="models--${MODEL//\//--}"
cd "${LATTE_ROOT}"
case "${LATTE_OUT}" in /*) out="${LATTE_OUT}" ;; *) out="${LATTE_ROOT}/${LATTE_OUT}" ;; esac
session="${LATTE_ROOT}/sessions/job-${SLURM_JOB_ID}"
mkdir -p "${LATTE_ROOT}/sessions"
work="/tmp/latte-${USER}-${SLURM_JOB_ID}"
mkdir -p "${work}"
server_pid=''
driver_pid=''

cleanup() {
    status=$?
    trap - EXIT TERM INT
    if [ -n "${driver_pid}" ]; then kill -TERM "${driver_pid}" 2>/dev/null || true; wait "${driver_pid}" 2>/dev/null || true; fi
    if [ -n "${server_pid}" ]; then
        kill -TERM "${server_pid}" 2>/dev/null || true
        for _ in $(seq 30); do kill -0 "${server_pid}" 2>/dev/null || break; sleep 1; done
        kill -KILL "${server_pid}" 2>/dev/null || true
    fi
    rm -rf "${work}"
    printf 'JOB_EXIT %s status=%s\n' "$(date -Is)" "${status}"
    exit "${status}"
}
trap cleanup EXIT
# A job limit or scancel: pass the stop to the driver, which passes it to the harness, then clean up.
trap 'echo "JOB_SIGTERM $(date -Is)"; if [ -n "${driver_pid}" ]; then kill -TERM "${driver_pid}" 2>/dev/null || true; wait "${driver_pid}" || true; fi; exit 143' TERM INT

echo "JOB_START $(date -Is) node=$(hostname) job=${SLURM_JOB_ID} task=${LATTE_TASK} out=${out}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

# Pinned environment from local wheels only, installed on node-local disk (no network, nothing on the shared file system).
module load anaconda/2023.09
export PIP_NO_CACHE_DIR=1 UV_CACHE_DIR="${work}/uv-cache" UV_OFFLINE=1
python -m venv "${work}/venv"
"${work}/venv/bin/python" -m pip install --quiet --no-index --find-links "${LATTE_ROOT}/wheelhouse" uv
"${work}/venv/bin/uv" pip install --quiet --python "${work}/venv/bin/python" --no-index --find-links "${LATTE_ROOT}/wheelhouse" \
    -r "${LATTE_ROOT}/repo/cluster/requirements-offline.lock"
"${work}/venv/bin/uv" pip check --python "${work}/venv/bin/python"
export PATH="${work}/venv/bin:${PATH}"

# Model at the pinned revision, offline; compile caches on node-local disk.
export HF_HOME="${work}/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 OMP_NUM_THREADS=4
export XDG_CACHE_HOME="${work}/cache" VLLM_CACHE_ROOT="${work}/vllm-cache" TRITON_CACHE_DIR="${work}/triton" TORCHINDUCTOR_CACHE_DIR="${work}/inductor"
snapshot="${HF_HOME}/hub/${MODEL_CACHE}/snapshots/${REVISION}"
mkdir -p "${snapshot}" "${HF_HOME}/hub/${MODEL_CACHE}/refs"
cp "${MODEL_DIR}/"* "${snapshot}/"
printf '%s' "${REVISION}" > "${HF_HOME}/hub/${MODEL_CACHE}/refs/main"

# A free port: GPU nodes are shared with other jobs.
port=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
kv_flag=()
if [ -n "${LATTE_KV_BYTES:-}" ]; then kv_flag=(--kv-cache-memory-bytes "${LATTE_KV_BYTES}"); fi
server=(vllm serve "${MODEL}" --revision "${REVISION}" --tokenizer-revision "${REVISION}" --dtype bfloat16
        --max-model-len 5120 --gpu-memory-utilization 0.85 "${kv_flag[@]}" --enable-prefix-caching --max-num-seqs 128
        --host 127.0.0.1 --port "${port}" --served-model-name m --seed 20261104)
server_log="${LATTE_ROOT}/sessions/job-${SLURM_JOB_ID}-server.log"
VLLM_USE_FLASHINFER_SAMPLER=0 "${server[@]}" > "${server_log}" 2>&1 &
server_pid=$!

expect=()
if [ -n "${LATTE_EXPECT_KV:-}" ]; then expect=(--expect-kv-tokens "${LATTE_EXPECT_KV}"); fi
task_args=()
if [ -n "${LATTE_ARGS_FILE:-}" ]; then mapfile -t task_args < "${LATTE_ARGS_FILE}"; fi
cd "${LATTE_ROOT}/repo/tcr_pipeline_full/tcr_pipeline"
python cluster_job.py --task "${LATTE_TASK}" --out "${out}" --session-dir "${session}" --url "http://127.0.0.1:${port}" --model m \
    --model-name "${MODEL}" --model-revision "${REVISION}" --server-pid "${server_pid}" --server-log "${server_log}" --server-command "VLLM_USE_FLASHINFER_SAMPLER=0 ${server[*]}" \
    --host "Columbia Insomnia, $(hostname), 1x $(nvidia-smi --query-gpu=name --format=csv,noheader | head -1), Slurm job ${SLURM_JOB_ID}" \
    --expect-gpu "${LATTE_EXPECT_GPU:-RTX A6000}" "${expect[@]}" -- "${task_args[@]}" &
driver_pid=$!
code=0
wait "${driver_pid}" || code=$?
driver_pid=''
exit "${code}"
