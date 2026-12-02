# #11 follow-up run record
- Started 2026-11-28 from worktree /root/hpml-run-issue11 at commit 5ffba14 (clean), same server as #11 (KV 55,664 tokens), right after #11 finished.
- Output: /root/hpml-final-project/evaluation-results/issue11b-long-phase-4080-20261128 ; log: evaluation-resources/issue11b-long-phase-4080/run.log ; harness pid in manifest.json segments[-1].pid.
- Schedule as generated: warm-up 0-60 s, light 60-669 s, contended 669-1278 s, plus an empty phase 1278-1278 s from float rounding at the window end (contains no jobs; noted, not changed).
- Resume: resume --out <output> from the same worktree.
