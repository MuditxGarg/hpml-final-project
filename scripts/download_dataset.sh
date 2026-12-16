#!/usr/bin/env bash
# Download MATH-500 and the model tokenizer, then build the prompt file, question cohort and answer key in data/.
set -euo pipefail
cd "$(dirname "$0")/.."
source configs/experiment.env
python scripts/build_prompts.py "$DATA/prompts.json"
DATA_ABS=$(realpath "$DATA")
if [ ! -e "$DATA_ABS/plan/plan.json" ]; then
  cd tcr_pipeline_full/tcr_pipeline
  python 15_matched_real_answers.py prepare --prompts "$DATA_ABS/prompts.json" --labels tcr_results/main/rollouts_v2 \
    --out "$DATA_ABS/plan" --questions "$QUESTIONS" --proportional --seed "$PLAN_SEED"
fi
