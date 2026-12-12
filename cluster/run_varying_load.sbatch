#!/bin/bash
# Varying-load experiment on one A6000 (docs/plans/varying-load.md). Run from the staging directory on Insomnia, either
# submitted with sbatch or with bash inside an interactive session (srun --pty -A edu -p short --gres=gpu:A6000:1 -t 0-08:00 ...).
# Settings travel in the environment (sbatch exports it by default; --export=VAR=... would split patterns at their commas):
#   MODE=calibrate SEED=1042 sbatch run_varying_load.sbatch
#   MODE=run SEEDS=20261123 PATTERNS=lc=light:300,contended:300 TARGET_FRACTION=0.05 bash run_varying_load.sbatch
# ACTIONS='' runs no fixed action; POLICIES=0 leaves out input/policies.json. The control cell is always added.
# The staging directory holds code/, input/, wheelhouse/, model/ and requirements-offline.lock.
#SBATCH --job-name=latte-varying-load
#SBATCH --no-requeue
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --gres=gpu:A6000:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=0-08:00
#SBATCH --signal=B:TERM@120
#SBATCH --output=latte-varying-load-%j.out
#SBATCH --error=latte-varying-load-%j.err
set -euo pipefail
: "${MODE:?set MODE=calibrate or MODE=run}"
remote_root="${PWD}"  # the staging directory: sbatch starts here, and an interactive run must be started here
stamp="${SLURM_JOB_ID}-$(date +%Y%m%dT%H%M%S)"  # several runs can share one interactive session
local_root="/tmp/latte-varying-${USER}-${stamp}"
result_root="${remote_root}/results/job-${stamp}-${MODE}"
mkdir -p "${local_root}" "${result_root}"
start_epoch=$(date +%s)
limit_s=$(squeue -h -j "${SLURM_JOB_ID}" -o %l | awk -F'[-:]' '{s=0; for (i=1; i<=NF; i++) s=s*60+$i; if (NF==4) s=$1*86400+$2*3600+$3*60+$4; print s}')
server_pid=''
function save_results() {
    status=$?
    trap - EXIT TERM INT
    if [ -n "${server_pid}" ]; then kill "${server_pid}" 2>/dev/null || true; fi
    if [ -d "${local_root}/run" ]; then cp -r "${local_root}/run/." "${result_root}/"; fi
    for name in server.log install.log hardware.txt hardware.json power-before.txt power-after.txt environment.txt server_command.txt; do
        if [ -f "${local_root}/${name}" ]; then cp "${local_root}/${name}" "${result_root}/"; fi
    done
    printf 'JOB_EXIT %s status=%s\n' "$(date -Is)" "${status}"
    exit "${status}"
}
trap save_results EXIT
trap 'exit 143' TERM INT
cp -r "${remote_root}/code" "${remote_root}/input" "${local_root}/"
cd "${local_root}"
module load anaconda/2023.09
export OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
export HF_HOME="${local_root}/hf-cache"
export PIP_NO_CACHE_DIR=1
nvidia-smi > hardware.txt
nvidia-smi --query-gpu=uuid,name,driver_version --format=csv >> hardware.txt
if ! nvidia-smi --query-gpu=name --format=csv,noheader | grep -q "RTX A6000"; then
    echo "Expected RTX A6000; refusing hardware change" >&2
    exit 1
fi
# The power limit cannot be changed without root; record it and the clocks before and after (power matching).
nvidia-smi -q -d POWER,CLOCK > power-before.txt
python - <<'PY'
import json, os, subprocess
fields = 'name,uuid,driver_version,memory.total,power.limit,power.default_limit'
values = subprocess.check_output(['nvidia-smi', f'--query-gpu={fields}', '--format=csv,noheader'], text=True).strip().split(', ')
json.dump(dict(zip(fields.split(','), values), node=os.environ.get('SLURMD_NODENAME'), job=os.environ['SLURM_JOB_ID'],
               cluster='Insomnia', kv_cache_tokens_required=55664), open('hardware.json', 'w'), indent=2)
PY
python -m venv .venv
.venv/bin/python -m pip install --no-index --find-links "${remote_root}/wheelhouse" uv > install.log 2>&1
export UV_CACHE_DIR="${local_root}/uv-cache"
export UV_OFFLINE=1 HF_HUB_OFFLINE=1
.venv/bin/uv pip install --python .venv/bin/python --no-index \
    --find-links "${remote_root}/wheelhouse" \
    -r "${remote_root}/requirements-offline.lock" >> install.log 2>&1
.venv/bin/uv pip check --python .venv/bin/python >> install.log 2>&1
model_snapshot="${HF_HOME}/hub/models--Qwen--Qwen3-1.7B/snapshots/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
mkdir -p "${model_snapshot}"
cp -r "${remote_root}/model/." "${model_snapshot}/"
.venv/bin/python -m pip freeze > environment.txt
export PATH="${local_root}/.venv/bin:${PATH}"
# The plan needs vLLM 0.32.0 built for CUDA 12.9 with --kv-cache-memory-bytes; refuse anything else before starting a server.
vllm_version=$(python -c 'import vllm; print(vllm.__version__)')
echo "vllm ${vllm_version}" >> environment.txt
case "${vllm_version}" in
0.32.0*) ;;
*) echo "Expected vLLM 0.32.0, found ${vllm_version}; check the wheelhouse" >&2; exit 1 ;;
esac
if ! vllm serve --help=all 2>/dev/null | grep -q -- '--kv-cache-memory-bytes' && ! vllm serve --help 2>/dev/null | grep -q -- '--kv-cache-memory-bytes'; then
    echo "This vLLM build has no --kv-cache-memory-bytes; the KV cache cannot be pinned" >&2
    exit 1
fi
# Two jobs on one node must not share a port: a fixed 8001 let a second job's checks reach the first job's server.
port=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export LATTE_PORT="${port}"
# The 4080 server command with the KV cache pinned to 55,664 tokens (docs/plans/varying-load.md).
export VLLM_USE_FLASHINFER_SAMPLER=0
server_args=(vllm serve Qwen/Qwen3-1.7B --revision 70d244cc86ccca08cf5af4e1e306ecf908b1ad5e --tokenizer-revision 70d244cc86ccca08cf5af4e1e306ecf908b1ad5e
             --dtype bfloat16 --max-model-len 5120 --gpu-memory-utilization 0.85 --kv-cache-memory-bytes 6384689000 --enable-prefix-caching
             --max-num-seqs 128 --served-model-name m --host 127.0.0.1 --port "${port}" --seed 20261104)
printf '%q ' VLLM_USE_FLASHINFER_SAMPLER=0 "${server_args[@]}" > server_command.txt
"${server_args[@]}" > server.log 2>&1 &
server_pid=$!
export LATTE_SERVER_PID="${server_pid}"
export LATTE_SESSION_DEADLINE_EPOCH=$((start_epoch+limit_s-180))
python - <<'PY'
import os,time,urllib.request
limit=min(time.time()+900,int(os.environ['LATTE_SESSION_DEADLINE_EPOCH'])-900)
while time.time()<limit:
    try: os.kill(int(os.environ['LATTE_SERVER_PID']),0)
    except ProcessLookupError: raise SystemExit('Model server exited; see server.log')
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{os.environ['LATTE_PORT']}/health",timeout=2) as r:
            if r.status==200: break
    except Exception: time.sleep(2)
else: raise SystemExit('Server not ready within setup budget')
PY
if ! grep -Eq 'KV cache size: 55,?664 tokens' server.log; then
    echo "KV cache is not 55,664 tokens; refusing to run (see server.log)" >&2
    exit 1
fi
# Short unscored warmup; the runners check that the server is idle before measuring.
python - <<'PY'
import json,os,urllib.request
body=json.dumps(dict(model='m',prompt='Compute 1+1:',max_tokens=8,temperature=0)).encode()
with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{os.environ['LATTE_PORT']}/v1/completions",data=body,headers={'Content-Type':'application/json'}),timeout=60) as r: print(r.read().decode())
PY
case "${MODE}" in
calibrate)
    python code/13_sustained_calibration.py --url "http://127.0.0.1:${port}" --model m \
        --lengths input/lengths_v2.json --prompts input/prompts.json --hardware-json hardware.json \
        --reference-budget 1024 --seed "${SEED:?set SEED}" --output run
    ;;
run)
    policy_args=()
    if [ "${POLICIES:-1}" = 1 ]; then policy_args=(--policies input/policies.json); fi
    # shellcheck disable=SC2086  # ACTIONS, PATTERNS and SEEDS are space-separated lists
    python code/15_matched_real_answers.py run --url "http://127.0.0.1:${port}" --model m \
        --plan input/plan.json --calibration input/calibration.json --lengths input/lengths_v2.json \
        --prompts input/prompts.json --hardware-json hardware.json \
        --actions ${ACTIONS-1:0 4:0 1:2048} "${policy_args[@]}" \
        --patterns ${PATTERNS:?set PATTERNS} --seeds ${SEEDS:?set SEEDS} \
        --target-fraction "${TARGET_FRACTION:?set TARGET_FRACTION from the addendum}" \
        --deadline-epoch "${LATTE_SESSION_DEADLINE_EPOCH}" --out run
    ;;
*)
    echo "unknown MODE ${MODE}" >&2
    exit 2
    ;;
esac
nvidia-smi -q -d POWER,CLOCK > power-after.txt
