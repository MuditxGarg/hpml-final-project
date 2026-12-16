# L40S validation registration

At 18:25 EST on December 12, 2026, jobs `14345111` and `14345112` were waiting for priority for their two registered replays of excerpt 4. Audit `14345113` follows both replays. Verifier `14345114` independently reconstructs the published result from the raw requests. CPU job **14385344** waits for that verifier. It records the outcome and submits the four held-out pairs only when both the latency and quality criteria pass. [Decision criteria](design.md)

CPU preparation job `14385318` sealed this follow-up at 23:25 UTC on December 12. The inherited `registered_utc` field in the execution protocol dates the original December 9 workload registration. The four held-out orders, window hashes, code hash and input hash are in the execution protocol. Its SHA-256 is `b9557c284cfa1779ebd177d4f619e90f48803917f62118d95881816906343224`. [Execution protocol](protocol.json) · [Parent protocol](../2026-12-09-burst-interference/protocol.json)

The active checkout receives `parent-result.json` and the independent publication under `evaluation-results/replica-validation-20261212/`. A qualifying parent result also produces `validation-result.json` after the four held-out jobs and their audit complete. The CPU suite passed all 235 tests in Slurm job `14385317`.
