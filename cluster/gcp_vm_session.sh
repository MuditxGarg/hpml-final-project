#!/bin/bash
# Startup script of a single-GPU GCP VM: the calibration and then the matched run of one GPU, the same flow as
# cluster/latte_job.sbatch. It runs on every boot. After a restart (for example a spot preemption, where the VM is
# stopped and started again) a finished calibration is kept, an unfinished one is set aside and repeated, and the
# matched run resumes at its next unfinished cell. Results are copied to a Cloud Storage bucket every 30 minutes and
# at the end, and then the VM powers itself off, so it stops billing for the GPU. See docs/cluster-runs.md.
#
# Instance metadata (all required unless marked optional):
#   latte-commit       repository commit to run (on GitHub, or contained in latte-repo-bundle)
#   latte-repo-bundle  optional: gs:// path of a git bundle of this repository. The code then comes from it and the VM needs
#                      no GitHub access, which a private repository requires. Without it the VM clones from GitHub
#   latte-task         calibrate | matched | calibrate+matched
#   latte-out          run name; results go to /opt/latte/runs/<name>-calibration and <name>-matched,
#                      and to gs://<bucket>/runs/<name>/
#   latte-cal-args     calibration arguments, one per line (calibrate and calibrate+matched)
#   latte-args         matched-run arguments, one per line (matched and calibrate+matched); with calibrate+matched,
#                      --calibration is added and points at this VM's calibration
#   latte-bucket       Cloud Storage bucket for inputs (gs://<bucket>/inputs/, copied to /opt/latte/inputs) and results
#   latte-end-epoch    Unix time after which no matched cell may start (the VM's maximum run time minus a margin)
#   latte-host         machine description for the hardware record
#   latte-kv-bytes     optional: pin the KV cache by bytes
#   latte-expect-kv    optional: refuse a server with another KV cache size
#   latte-expect-gpu   optional: refuse another GPU model (for example "L4")
#   latte-arms         optional, matched only: one "<max-num-seqs> <seed>" pair per line. Each line starts a fresh server
#                      with that request limit and runs latte-args (which must not set --seeds) for that seed into
#                      <name>-s<limit>-seed<seed>-matched, in the order given. Without it: one server, limit 128
#   latte-model        optional: Hugging Face model id (default Qwen/Qwen3-1.7B)
#   latte-revision     optional: model revision (default the pinned Qwen3-1.7B revision)
#   latte-model-files  optional: hash list under cluster/ for the model files (default model-files.sha256)
# For a local check of the control flow, LATTE_ROOT and LATTE_MD_DIR (a directory with one file per metadata key)
# replace /opt/latte and the metadata server.
set -uo pipefail
ROOT=${LATTE_ROOT:-/opt/latte}
mkdir -p "${ROOT}/sessions" "${ROOT}/runs" "${ROOT}/inputs"
exec >> "${ROOT}/startup.log" 2>&1
md() {
    if [ -n "${LATTE_MD_DIR:-}" ]; then cat "${LATTE_MD_DIR}/$1" 2>/dev/null; return; fi
    curl -fs -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}
MODEL=$(md latte-model); MODEL=${MODEL:-Qwen/Qwen3-1.7B}
REVISION=$(md latte-revision); REVISION=${REVISION:-70d244cc86ccca08cf5af4e1e306ecf908b1ad5e}
MODEL_FILES=$(md latte-model-files); MODEL_FILES=${MODEL_FILES:-model-files.sha256}
MODEL_CACHE="models--${MODEL//\//--}"
stop_server() {  # the server runs in its own process group, so its workers stop with it
    if [ -n "${server_pid:-}" ]; then
        kill -TERM -- "-${server_pid}" 2>/dev/null
        for _ in $(seq 60); do kill -0 -- "-${server_pid}" 2>/dev/null || break; sleep 1; done
        kill -KILL -- "-${server_pid}" 2>/dev/null
        server_pid=''
    fi
}
sync_results() {
    if [ -n "${BUCKET:-}" ] && [ -n "${NAME:-}" ]; then
        gcloud storage rsync --recursive "${ROOT}/runs" "gs://${BUCKET}/runs/${NAME}/runs" || true
        gcloud storage rsync --recursive "${ROOT}/sessions" "gs://${BUCKET}/runs/${NAME}/sessions" || true
        gcloud storage cp "${ROOT}/startup.log" "gs://${BUCKET}/runs/${NAME}/startup.log" || true
    fi
}
finish() {
    echo "SESSION_END $(date -Is) $*"
    [ -n "${syncer:-}" ] && { pkill -P "${syncer}" 2>/dev/null; kill "${syncer}" 2>/dev/null; }
    stop_server
    sync_results
    shutdown -h now
    exit 0
}
fail() { echo "SESSION_FAILED $(date -Is) $*"; finish failed; }
echo "BOOT $(date -Is) $(hostname)"
COMMIT=$(md latte-commit) || fail 'no latte-commit'
TASK=$(md latte-task) || fail 'no latte-task'
NAME=$(md latte-out) || fail 'no latte-out'
BUCKET=$(md latte-bucket) || fail 'no latte-bucket'
END_EPOCH=$(md latte-end-epoch) || fail 'no latte-end-epoch'
HOST=$(md latte-host) || fail 'no latte-host'
KV_BYTES=$(md latte-kv-bytes || true)
EXPECT_KV=$(md latte-expect-kv || true)
EXPECT_GPU=$(md latte-expect-gpu || true)
case "${TASK}" in calibrate|matched|calibrate+matched) ;; *) fail "unknown latte-task ${TASK}" ;; esac
if [[ "${TASK}" == *calibrate* ]]; then md latte-cal-args > "${ROOT}/cal.args" || fail 'no latte-cal-args'; fi
if [[ "${TASK}" == *matched* ]]; then md latte-args > "${ROOT}/matched.args" || fail 'no latte-args'; fi

for _ in $(seq 60); do nvidia-smi > /dev/null 2>&1 && break; sleep 10; done
nvidia-smi --query-gpu=name,memory.total,driver_version,power.limit --format=csv,noheader || fail 'no GPU driver'

# Code at the pinned commit, inputs from the bucket.
REPO_BUNDLE=$(md latte-repo-bundle || true)
source=https://github.com/MuditxGarg/hpml-final-project
if [ -n "${REPO_BUNDLE}" ]; then
    source="${ROOT}/repo.bundle"
    gcloud storage cp "${REPO_BUNDLE}" "${source}" || fail 'repository bundle'
fi
if [ ! -d "${ROOT}/repo/.git" ]; then
    git clone -q "${source}" "${ROOT}/repo" || fail 'clone'
fi
if [ -n "${REPO_BUNDLE}" ]; then
    git -C "${ROOT}/repo" fetch -q "${source}" '+refs/heads/*:refs/remotes/bundle/*' || fail 'fetch from bundle'
else
    GIT_TERMINAL_PROMPT=0 git -C "${ROOT}/repo" fetch -q origin || true  # a commit already on the disk still runs
fi
git -C "${ROOT}/repo" checkout -q "${COMMIT}" || fail "checkout ${COMMIT}"
gcloud storage rsync --recursive "gs://${BUCKET}/inputs" "${ROOT}/inputs" || fail 'inputs'

# The locked environment (the same lock as the Insomnia jobs), installed once on the persistent disk.
if [ ! -f "${ROOT}/venv/.complete" ]; then
    rm -rf "${ROOT}/venv"
    export UV_INSTALL_DIR="${ROOT}/uv-bin" UV_CACHE_DIR="${ROOT}/uv-cache" UV_PYTHON_INSTALL_DIR="${ROOT}/uv-python"
    curl -LsSf https://astral.sh/uv/install.sh | sh || fail 'uv install'
    "${ROOT}/uv-bin/uv" venv --python 3.11 "${ROOT}/venv" || fail 'venv'
    "${ROOT}/uv-bin/uv" pip install --python "${ROOT}/venv/bin/python" --no-deps --index-strategy unsafe-best-match \
        --extra-index-url https://download.pytorch.org/whl/cu129 --extra-index-url https://wheels.vllm.ai/0.32.0/cu129 \
        --extra-index-url https://download.pytorch.org/whl/cpu -r "${ROOT}/repo/cluster/requirements-offline.lock" || fail 'lock install'
    "${ROOT}/uv-bin/uv" pip check --python "${ROOT}/venv/bin/python" || fail 'pip check'
    touch "${ROOT}/venv/.complete"
fi
export PATH="${ROOT}/venv/bin:${PATH}"

# Model files at the pinned revision, checked against the hashes in the repository.
export HF_HOME="${ROOT}/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 OMP_NUM_THREADS=4
snapshot="${HF_HOME}/hub/${MODEL_CACHE}/snapshots/${REVISION}"
mkdir -p "${snapshot}" "${HF_HOME}/hub/${MODEL_CACHE}/refs"
printf '%s' "${REVISION}" > "${HF_HOME}/hub/${MODEL_CACHE}/refs/main"
while read -r sum file; do
    if [ -f "${snapshot}/${file}" ] && [ "$(sha256sum < "${snapshot}/${file}" | cut -d' ' -f1)" = "${sum}" ]; then continue; fi
    curl -fsSL --retry 5 -o "${snapshot}/${file}.partial" "https://huggingface.co/${MODEL}/resolve/${REVISION}/${file}" || fail "download ${file}"
    mv "${snapshot}/${file}.partial" "${snapshot}/${file}"
done < "${ROOT}/repo/cluster/${MODEL_FILES}"
(cd "${snapshot}" && sha256sum -c --quiet "${ROOT}/repo/cluster/${MODEL_FILES}") || fail 'model hashes'

( while true; do sleep 1800; sync_results; done ) &
syncer=$!

session="${ROOT}/sessions/boot-$(date +%Y%m%dT%H%M%S)"
server_log="${session}-server.log"
kv_flag=()
if [ -n "${KV_BYTES}" ]; then kv_flag=(--kv-cache-memory-bytes "${KV_BYTES}"); fi
start_server() {  # start_server <max-num-seqs>
    server=(vllm serve "${MODEL}" --revision "${REVISION}" --tokenizer-revision "${REVISION}" --dtype bfloat16
            --max-model-len 5120 --gpu-memory-utilization 0.85 "${kv_flag[@]}" --enable-prefix-caching --max-num-seqs "$1"
            --host 127.0.0.1 --port 8001 --served-model-name m --seed 20261104)
    VLLM_USE_FLASHINFER_SAMPLER=0 setsid "${server[@]}" > "${server_log}" 2>&1 &
    server_pid=$!
}
ARMS=$(md latte-arms || true)
if [ -n "${ARMS}" ] && [ "${TASK}" != matched ]; then fail 'latte-arms needs latte-task matched'; fi
if [ -z "${ARMS}" ]; then start_server 128; fi

expect=()
if [ -n "${EXPECT_KV}" ]; then expect+=(--expect-kv-tokens "${EXPECT_KV}"); fi
if [ -n "${EXPECT_GPU}" ]; then expect+=(--expect-gpu "${EXPECT_GPU}"); fi
cd "${ROOT}/repo/tcr_pipeline_full/tcr_pipeline" || fail 'no pipeline directory'
driver() {  # driver <task> <out> <session suffix> <args file> [extra task arguments]
    local task=$1 out=$2 suffix=$3 file=$4; shift 4
    local task_args; mapfile -t task_args < "${file}"
    python cluster_job.py --task "${task}" --out "${out}" --session-dir "${session}-${suffix}" --url http://127.0.0.1:8001 --model m \
        --model-name "${MODEL}" --model-revision "${REVISION}" --server-pid "${server_pid}" --server-log "${server_log}" --server-command "VLLM_USE_FLASHINFER_SAMPLER=0 ${server[*]}" \
        --host "${HOST}" --end-epoch "${END_EPOCH}" --margin-s 0 "${expect[@]}" -- "${task_args[@]}" "$@"
}

cal="${ROOT}/runs/${NAME}-calibration"
if [[ "${TASK}" == *calibrate* ]]; then
    if [ -f "${cal}/calibration.json" ] && python -c "import json,sys; sys.exit(json.load(open('${cal}/calibration.json'))['status'] != 'complete')" 2>/dev/null; then
        echo "CALIBRATION_KEPT ${cal}"
    else
        if [ -e "${cal}" ]; then mv "${cal}" "${cal}.unfinished-$(date +%Y%m%dT%H%M%S)"; echo "CALIBRATION_SET_ASIDE ${cal}"; fi
        driver calibrate "${cal}" calibrate "${ROOT}/cal.args" || fail "calibration exit $?"
        python -c "import json,sys; sys.exit(json.load(open('${cal}/calibration.json'))['status'] != 'complete')" || fail 'calibration not complete'
    fi
    sync_results
fi
if [ -n "${ARMS}" ]; then
    while read -r limit seed; do
        [ -n "${limit}" ] || continue
        arm="s${limit}-seed${seed}"
        out="${ROOT}/runs/${NAME}-${arm}-matched"
        if python -c "import json,sys; sys.exit(json.load(open('${out}/manifest.json'))['status'] != 'complete')" 2>/dev/null; then
            echo "ARM_KEPT ${arm}"; continue
        fi
        if [ "$(date +%s)" -ge "${END_EPOCH}" ]; then echo "ARM_SKIPPED_DEADLINE ${arm}"; continue; fi
        stop_server
        server_log="${session}-${arm}-server.log"
        start_server "${limit}"
        driver matched "${out}" "${arm}" "${ROOT}/matched.args" --seeds "${seed}" < /dev/null
        echo "ARM_EXIT $(date -Is) ${arm} code=$?"
        sync_results
    done <<< "${ARMS}"
    echo "ARMS_DONE ${NAME}"
elif [[ "${TASK}" == *matched* ]]; then
    extra=()
    if [[ "${TASK}" == calibrate+matched ]]; then extra=(--calibration "${cal}/calibration.json"); fi
    driver matched "${ROOT}/runs/${NAME}-matched" matched "${ROOT}/matched.args" "${extra[@]}"
    code=$?
    echo "MATCHED_EXIT $(date -Is) code=${code}"
fi
finish done
