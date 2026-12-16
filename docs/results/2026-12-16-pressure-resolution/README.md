# How much can six live blocks distinguish?

**If the adaptive policy and even one comparator differ in only one or two blocks, the six-block bootstrap cannot show a strictly positive lower bound.** This statement requires exact matches in both timely counts and elapsed time in the remaining blocks. Similar stop decisions alone do not imply identical measurements. The calculation is prospective. Slurm job `14447738` was still pending when we ran it.

The [frozen design](../2026-12-16-budget-routing/inputs/live-design.json) measures 72 requests across six blocks. It compares adaptive throughput with the best of 25 fixed actions and four load-blind policies, selecting the best comparator again in each resample. It also reports the grid alone. The primary metric counts correct targets returned by 87 seconds per whole GPU-second. A positive pooled difference and positive one-sided 95% lower bound are both required, with all cells complete and valid and both pressure states observed.

## A limit on the evidence

If only *k* blocks differ from one comparator, a random draw of six blocks with replacement omits all differences with probability ((6 − *k*) / 6)⁶. That draw ties the comparator or loses to a stronger one. The table checks every choice of affected blocks against the actual random seed and number of draws in the frozen program.

| Differing blocks | Exact probability of omitting all of them | Range with the registered 20,000 draws |
|---:|---:|---:|
| 1 | 33.490% | 32.935–33.790% |
| 2 | 8.779% | 8.340–9.000% |
| 3 | 1.563% | 1.415–1.675% |
| 4 | 0.137% | 0.090–0.165% |
| 5 | 0.002% | 0–0.005% |
| 6 | 0% | 0% |

Three differing blocks are necessary under these assumptions. They need not suffice. For example, suppose every block has the same duration and each difference is a one-answer win, tie or one-answer loss against one rival. Three wins and three ties give a positive exact fifth percentile. Even five wins and a loss leave 6.23% of draws nonpositive. These are arithmetic examples with hypothetical outcomes. They are not estimates of live power.

The [earlier pressure audit](../2026-12-16-budget-routing/README.md) found only four changed exits among 1,152 archived paths on the scheduled questions. All four concerned the same question in block 3. The GPU experiment uses fresh generations. Its timing, pressure and queue effects are unknown. Even a positive throughput comparison would need a check that the adaptive policy actually changed decisions in response to pressure.

## How to interpret the completed job

1. Preserve the registered decision. Use the existing audit to check the lock, cells, offer identities, token accounting, pressure readings and the registered bootstrap. Inspect both the fixed grid and all 29 alternatives.
2. Compare with the two constant-pressure versions of the same policy. Count the blocks with observed pressure-sensitive decisions. A gain over the fixed grid alone does not identify the value of using server state.
3. Enumerate all 46,656 ordered resamples through 462 multiplicity patterns. Inspect the exact fifth percentile, nonpositive probability, leave-one-block-out differences and how often each comparator wins. Any sensitivity to Monte Carlo sampling should be reported alongside the original decision.
4. Separate additional correct answers from shorter GPU time. For pooled counts *A*, *B* and durations *T*, *U*, the count contribution is (A − B)(1/T + 1/U)/2. The duration contribution is (A + B)(1/T − 1/U)/2. Their sum is A/T − B/U. Also inspect the sign after assigning both arms the adaptive duration in each block. The timing tolerance holds successes fixed and shifts every adaptive duration up and each rival duration down by the same number of seconds. It takes the first crossing over all rivals, capped by the shortest rival cell.

## Reproduce on CPU

The first command needs only NumPy and repository data. The second requires a **completed** output directory from the frozen job. It runs the integrity checks before computing supplementary contrasts, writes a new report and leaves the original files alone.

~~~sh
code=tcr_pipeline_full/tcr_pipeline/block_resolution.py
python "$code" --output evaluation-results/six-block-check.json
python "$code" --live "$COMPLETED_RUN" --output evaluation-results/live-sensitivity.json
~~~

CPU job `14456738` computed the [omission and sign-pattern tables](resolution.json). Job `14456744` tested the exact calculations, timing perturbations, a simulated read-only import and the existing pressure checks. [Design](design.md) · [Analysis](../../../tcr_pipeline_full/tcr_pipeline/block_resolution.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_block_resolution.py)
