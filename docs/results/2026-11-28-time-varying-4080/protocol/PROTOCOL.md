# Issue #11: frozen time-varying comparison on the RTX 4080 (written before the run, 2026-11-28)

Nothing below may change after the first cell starts. Any deviation is written into `DEVIATIONS.md` next to this file, with its reason, before the affected data is looked at.

## Fixed inputs
- Cohort: `matched-real-answers-plan-150q-proportional-seed20261119/plan.json` (150 questions), with its `gold.json`.
- Calibration: `sustained-calibration-4080-20261115-seed1042`. Light rate 1.2314943584721938 req/s, contended 2.4629887169443876 req/s, latency targets 20.92 s (tight) and 41.84 s (loose).
- Server: the standard 4080 command, with the KV cache pinned to 55,664 tokens, checked in the log before the run.
- Code: the commit of the merged #8, #9 and #10 changes, recorded in the manifest. The tree must be clean.
- Seeds: **20261201, 20261202, 20261203**. No earlier run has used them.
- Schedules: `--schedules step square --phase-s 300`. The window is 1,218 s; step phases are 406 s; square phases are 300 s, starting light.
- Entries, all in the same randomised block: control, `(1,0)`, `(4,0)`, `(1,2048)`, `kv-ladder` and `mix-kv-ladder`, from `policy-kv-ladder-and-mixture-4080-20261116/policies.json` (unchanged thresholds and shares).
- That gives 6 blocks × 6 cells = 36 cells, about 14 to 15 h. Interruptions are handled with `resume`.

## Primary metric and decision rule
- Primary metric: correct within the loose target (41.84 s) over the whole window, per schedule.
- Best fixed action: for each schedule, the fixed action with the highest primary metric, picked in hindsight.
- **A schedule passes** if `kv-ladder` minus that schedule's best fixed action has a paired 95% bootstrap interval (2,000 resamples of questions) entirely above zero.
- **#11 passes** if both schedules pass. If exactly one passes, it is reported as a partial pass, naming the schedule. If neither passes, #11 fails.

## Reported next to the primary result
- Correct within the tight target. Correct within the loose target per GPU-second. Each entry against every other entry.
- Per load phase (the `phases` output): light and contended phases separately, per schedule.
- Background p95 by phase, preemptions, KV maximum and the waiting maximum per cell.
- The `mix-kv-ladder` baseline always appears next to `kv-ladder`.
- Transport completion and answer validity are reported separately, with every failure kept in the denominators.

## Machine-state rule
- The power check uses a tolerance of 10%. If any cell of a block is flagged against its segment control, that block is rerun once with the same seed into a new directory, after the full run. Both versions are reported. The assembled result uses the rerun only if the rerun has no flagged cell; otherwise the original is used and the warning stays in the report.
- If a control's background p95 is more than 25% above the median control p95 of the run, its block is treated the same way.
