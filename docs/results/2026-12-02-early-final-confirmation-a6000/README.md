# Early final on an independent cohort with reversed order

Fixed early final minus standard cheap measured **+0.471 (95% CI +0.020 to +0.894) correct on-time answers per attributed GPU-second**. The timely-correct fraction difference was -0.020 (95% CI -0.100 to +0.060). The efficiency interval cleared zero and all eight early-final background phases passed. The quality interval allowed a ten-point loss, exceeding the five-point limit for a change of default.

| Condition | Timely / jobs | Eventual correct | Tokens | Timely / attributed GPU-s | Whole-cell goodput / s |
|---|---:|---:|---:|---:|---:|
| 1:0 | 27/50 | 27 | 43,868 | 1.743 | 2.390 |
| fixed-early-final | 26/50 | 26 | 33,281 | 2.214 | 2.416 |

The 50 questions exclude the 175 earlier live IDs. Standard cheap ran first, fixed early final second and the background control third. Fresh calibration accepted 2 and 4 background requests/s, with a loose deadline of 26.393 seconds. All 24 background checks passed. The power check recorded zero warnings.

Intervals resample 50 paired questions. This check has one serving seed and a different server and question cohort. The earlier pilot is reported separately. [Pilot results](../2026-12-02-early-final-a6000/README.md) · [Study design](design.md) · [Full results](result.json) · [Background phases](background-by-phase.csv) · [Allocation](slurm-accounting.txt)

## Paired answers

Both strategies answered 24/50 questions correctly on time. Standard cheap alone answered 3, and early final alone answered 2. The early-final strategy requested a second stage on 15 targets, and none of those continuations finished correctly on time. In the standard cell, 13/50 outputs reached 1,024 tokens. Tokens beyond this point accounted for 26.2% of the total. All 100 symbolic grades and output-token charges were independently checked against the raw stages. [Paired counts and checks](paired-answers.json) · [Analysis source](paired_confirmation.py)
