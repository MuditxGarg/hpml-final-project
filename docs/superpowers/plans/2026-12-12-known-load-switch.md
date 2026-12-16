# Known-load online comparison implementation

Execute the user-approved real-server comparison without additional approval steps. Protocol: ../../results/2026-12-12-known-load-switch/PROTOCOL.md.

1. Reuse pinned repository request generation, answer grading and open-loop timing. Add a standalone cluster driver with pure trace/assignment helpers; tests cover matched traces, exact quotas, phase reversal, transport-failure accounting and background feasibility.
2. Freeze inputs and deterministic cohort locally. Prepare an offline-cache Slurm runner, single A6000, free_short, 120 minutes, internal stop6900s, partial artifacts written after every cell, no resubmission.
3. Test helpers and short mocked execution locally. Validate shell, imports, offline model cache, input hashes and source manifest before submitting once. Record job ID immediately.
4. Follow the allocation to completion, retrieve raw answers/telemetry/accounting, grade on CPU, compare complete panels. Write an English report separating realized policy outcomes from diagnostics and uncertainty. Do not publish externally without instruction.
