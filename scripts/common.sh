# Shared by run_baseline.sh and run_optimized.sh. Calibrates once per machine, then runs and scores a matched comparison.
source configs/experiment.env
DATA_ABS=$(realpath "$DATA")
mkdir -p "$OUT"
OUT_ABS=$(realpath "$OUT")
HW="$DATA_ABS/hardware.json"
[ -e "$HW" ] || { echo "Describe this machine in $DATA/hardware.json (see configs/hardware.example.json)"; exit 1; }

matched_run() {  # name, then the run arguments that differ between baseline and optimized
  local name=$1; shift
  cd tcr_pipeline_full/tcr_pipeline
  if [ ! -e "$OUT_ABS/calibration/calibration.json" ]; then
    python 13_sustained_calibration.py --url "http://127.0.0.1:$PORT" --model m --lengths tcr_results/main/lengths_v2.json \
      --prompts "$DATA_ABS/prompts.json" --hardware-json "$HW" --reference-budget 1024 --output "$OUT_ABS/calibration"
  fi
  python 15_matched_real_answers.py run --plan "$DATA_ABS/plan/plan.json" --calibration "$OUT_ABS/calibration/calibration.json" \
    --lengths tcr_results/main/lengths_v2.json --prompts "$DATA_ABS/prompts.json" --hardware-json "$HW" \
    --url "http://127.0.0.1:$PORT" --model m --tokenizer "$MODEL" --tokenizer-revision "$REVISION" \
    --out "$OUT_ABS/$name" --seeds $SEEDS "$@"
  python 15_matched_real_answers.py score --out "$OUT_ABS/$name" --gold "$DATA_ABS/plan/gold.json"
}
