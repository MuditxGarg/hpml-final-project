#!/usr/bin/env bash
# Start the vLLM server the runs expect, in the foreground. The GPU must have no other client.
set -euo pipefail
cd "$(dirname "$0")/.."
source configs/experiment.env
VLLM_USE_FLASHINFER_SAMPLER=0 exec vllm serve "$MODEL" --revision "$REVISION" --tokenizer-revision "$REVISION" \
  --dtype bfloat16 --max-model-len 5120 --gpu-memory-utilization 0.85 --kv-cache-memory-bytes "$KV_CACHE_BYTES" \
  --enable-prefix-caching --max-num-seqs "$MAX_NUM_SEQS" --host 127.0.0.1 --port "$PORT" --served-model-name m --seed 20261104
