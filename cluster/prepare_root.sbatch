#!/bin/bash
# Fill LATTE_ROOT with the pinned wheels and model files, inside a CPU job (no work on the login node), then check
# that the wheelhouse alone installs the locked environment. Safe to submit again: finished downloads are kept.
#
#   sbatch --export=ALL,LATTE_ROOT=/insomnia001/depts/edu/users/$USER/latte LATTE_ROOT/repo/cluster/prepare_root.sbatch
# Another model: also export LATTE_MODEL, LATTE_REVISION, LATTE_MODEL_FILES (a hash list under cluster/) and
# LATTE_MODEL_DIR, for example Qwen/Qwen3-8B with model-files-qwen3-8b.sha256 into LATTE_ROOT/model-qwen3-8b.
#SBATCH --job-name=latte-prepare
#SBATCH --account=edu
#SBATCH --partition=short
#SBATCH --qos=free_short
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=03:00:00
#SBATCH --no-requeue
#SBATCH --output=latte-prepare-%j.out
set -euo pipefail
: "${LATTE_ROOT:?}"
MODEL=${LATTE_MODEL:-Qwen/Qwen3-1.7B}
REVISION=${LATTE_REVISION:-70d244cc86ccca08cf5af4e1e306ecf908b1ad5e}
MODEL_FILES=${LATTE_MODEL_FILES:-model-files.sha256}
MODEL_DIR=${LATTE_MODEL_DIR:-${LATTE_ROOT}/model}
repo="${LATTE_ROOT}/repo"
work="/tmp/latte-prepare-${USER}-${SLURM_JOB_ID}"
mkdir -p "${LATTE_ROOT}/wheelhouse" "${MODEL_DIR}" "${work}"
trap 'rm -rf "${work}"' EXIT
echo "PREPARE_START $(date -Is) node=$(hostname)"
module load anaconda/2023.09
python -V

# Wheels: exact pins, no dependency resolution, binary only; this node matches the run nodes (x86_64, Python 3.11).
# vLLM and torch come from their CUDA 12.9 indexes, which the node driver supports.
python -m pip download --quiet --no-deps --only-binary=:all: -d "${LATTE_ROOT}/wheelhouse" \
    --extra-index-url https://download.pytorch.org/whl/cu129 \
    --extra-index-url https://wheels.vllm.ai/0.32.0/cu129 \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r "${repo}/cluster/requirements-offline.lock" uv
echo "WHEELS $(ls "${LATTE_ROOT}/wheelhouse" | wc -l) files, $(du -sh "${LATTE_ROOT}/wheelhouse" | cut -f1)"

# Model files at the pinned revision, checked against the hashes of the laptop copy.
cd "${MODEL_DIR}"
while read -r sum name; do
    if [ -f "${name}" ] && [ "$(sha256sum < "${name}" | cut -d' ' -f1)" = "${sum}" ]; then continue; fi
    curl -fsSL --retry 5 -o "${name}.partial" "https://huggingface.co/${MODEL}/resolve/${REVISION}/${name}"
    mv "${name}.partial" "${name}"
done < "${repo}/cluster/${MODEL_FILES}"
sha256sum -c "${repo}/cluster/${MODEL_FILES}"

# The wheelhouse alone must install the locked environment.
python -m venv "${work}/venv"
"${work}/venv/bin/python" -m pip install --quiet --no-index --find-links "${LATTE_ROOT}/wheelhouse" uv
UV_CACHE_DIR="${work}/uv-cache" UV_OFFLINE=1 "${work}/venv/bin/uv" pip install --quiet --python "${work}/venv/bin/python" \
    --no-index --find-links "${LATTE_ROOT}/wheelhouse" -r "${repo}/cluster/requirements-offline.lock"
UV_OFFLINE=1 "${work}/venv/bin/uv" pip check --python "${work}/venv/bin/python"
"${work}/venv/bin/python" -c 'import vllm, torch, transformers, math_verify, pynvml; print("IMPORTS vllm", vllm.__version__, "torch", torch.__version__, "cuda", torch.version.cuda)'
echo "PREPARE_DONE $(date -Is)"
