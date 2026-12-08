# Controller work and quality: offline results package

Start with **RESULTS.md** for the English results section and **PRESENTATION_NOTES.md** for the three-figure talk track. Each figure is available as PNG and vector PDF under `figures/`.

The package separates actual paired serving comparisons from post-hoc fixed-output accounting. It does not implement a new controller, invent counterfactual accuracy, or infer GPU savings from token counts.

## Reproduce

Requires Python, NumPy and Matplotlib. Run from this directory:

```sh
python3 analyze.py
MPLCONFIGDIR=/tmp/latte-mpl python3 figures.py
```

The analysis environment used Python 3.13, NumPy 2.5.4 and Matplotlib 3.11.2. The scripts regenerate result tables and charts, leaving source CSVs unchanged.

- `sources.json`: pinned repository commit, source paths and hashes.
- `evidence/`: six preserved committed CSVs, sufficient for this analysis.
- `PROTOCOL.md`: recorded analysis choices before extended calculations.
- `results.json`: all 14 actual comparisons, 12 hypothetical budget points and four assignment diagnostics.
- `actual_comparisons.csv`, `tail_curves.csv`, `selection.csv`: derived tables for reuse.
- `verification.txt`: accounting checks and visual inspection scope.

Bootstrap intervals are paired within panel, conditional on observed generations; they are not server-level uncertainty estimates. The same 192-question cohort appears in multiple cache/load conditions. Do not sum those conditions into a larger independent cohort. The source studies use Qwen3-1.7B on L40S; this analysis does not generalize the numeric results to other models or GPUs.

Prepared locally December 8, 2026. No new GPU experiments or teammate data requests. Prepared for team review; no serving policy or experiment runner is changed.
