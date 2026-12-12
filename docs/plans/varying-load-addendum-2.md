# Addendum 2 to the varying-load pre-registration

Written 2026-11-27, after seeds 20261123 and 20261124 had run and before any cell of seed 20261125; completed 2026-11-30 with seed 20261125's node, end and power, before anything was scored. It records a change of node and a fix to the session script. Nothing in the pre-registration or in addendum 1 is changed.

## Node change

- Seed 20261123 ran on `ins093` (job 14061868), as in addendum 1.
- A second interactive session pinned to `ins093` (job 14070649) was queued with an estimated start of 2026-11-25 22:25, more than two days away, for priority. Every A6000 node was fully allocated, so this counts as the node being unavailable (pre-registration, Sessions). The request was cancelled.
- The remaining seeds were submitted as batch jobs without a node constraint. **Seed 20261124 ran on `ins089`** (job 14071176, 2026-11-23 16:02 to 20:20, exit 0). Seed 20261125: see below.
- Each comparison in the pass rule pairs cells of the same block, which always ran on one GPU of one node, so a block's paired differences do not mix nodes. Pooling across seeds does mix them, and the interpretation must say so.

## Power

Mean GPU power per cell, from `cells.json` (`power.draw` mean, W). The power limit could not be changed (no root), so every cell ran at the default 300 W limit.

| Seed | Node | Block | Lowest | Highest | Flagged (more than 10% below highest) |
|---|---|---|---|---|---|
| 20261123 | `ins093` | `cl` | 298.1 | 298.3 | no |
| 20261123 | `ins093` | `lc` | 298.0 | 298.1 | no |
| 20261124 | `ins089` | `cl` | 298.8 | 298.9 | no |
| 20261124 | `ins089` | `lc` | 298.6 | 298.9 | no |
| 20261125 | `ins084` | `cl` | 298.4 | 298.7 | no |
| 20261125 | `ins084` | `lc` | 298.6 | 298.7 | no |

No block is repeated. All six blocks completed every cell with no timeout, drop or error.

## Failed first attempt at seed 20261125

- Job 14071177 started on `ins089` at 16:22, while job 14071176 was running on another GPU of the same node, and stopped after 55 s with "KV cache is not 55,664 tokens; refusing to run". No cell ran.
- Cause: the script started every server on the fixed port 8001. The second job's health check was answered by the first job's server, and its own server log did not yet hold the KV-cache line, so the check stopped the job. The warmup request was never sent (no reply in the job's log), so the first job received only a `/health` request, which generates nothing. Seed 20261124 is unaffected.
- Fix: `cluster/run_varying_load.sbatch` now asks the operating system for a free port in each job and uses it for the server, the checks and the runner. The server command differs from the pre-registration only in its port, and `server_command.txt` records it. The logs of the failed attempt are kept in `results/job-14071177-20261123T162237-run`.

## Seed 20261125

Resubmitted with the fixed script; same command as addendum 1 with `SEEDS=20261125`. **It runs on `ins084`** (job 14140588, 2026-11-27 17:41 to 22:00, exit 0), so the three seeds ran on three different A6000 nodes: `ins093`, `ins089`, `ins084`. Its first cell started normally, which also shows that the server passed the 55,664-token KV-cache check on the new port.
