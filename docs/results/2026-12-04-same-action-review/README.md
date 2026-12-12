# PR #57 review — same-action diagnostic

Reviewed PR head 74888c6 against parent e77200a. Git fetch succeeded; the connected GitHub API returned 404 and gh is unavailable, so the review covers fetched code and committed evidence, not PR discussion metadata. No Discord/GitHub message was posted.

## Findings and local fixes

1. **P1 — mixed actions presented as same-setting noise.** The default .95 threshold permits genuinely different actions in up to 5% of jobs, while the opening explanation attributes the gap to batching without action changes. This attribution is not supported. Default is now 1.0; explicitly relaxed comparisons are labeled mixed_actions with minority counts. Even exact action agreement is a diagnostic of policy-versus-fixed cell differences, not pure random noise: overhead, scheduling, timing, and machine state can differ.
2. **P2 — matching asserted without verification.** Summary-only selection did not check seed sets or whether recorded choices covered all jobs. Added these checks where summary metadata is available and labeled all outputs summary_only_not_verified_per_request. Exact question/seed correspondence and request identity still require raw records; this patch does not claim to establish those from aggregate counts.
3. **P2 — committed legacy result files crash the tool.** Five existing summary files lack the policy field for fixed actions, causing KeyError. Missing policy now denotes a fixed action, consistent with the legacy schema. Added tests for the observed schema, mixed-action classification, seed mismatch and missing choice coverage; rejected invalid share thresholds and absent numeric paired intervals.

The inherited percentile intervals resample questions with seeds grouped. They are not an independent-repeat estimate of run-level variation. A confidence interval containing zero is not evidence of equivalence; scanning multiple intervals is exploratory. The revised module text and terminal warning state these limits.

## Reproduced results

Across committed summaries exposing actions and paired_differences, the original default produces seven comparisons. Its largest absolute gap is A100 light-load kv-switch vs depth: +0.04222, CI [0.01556, 0.07333], action agreement 99.56%. It is a mixed-action comparison, not an identical-action replication. The 0.07333 interval endpoint must not be described as an observed seven-point run-to-run difference.

The stricter default produces four aggregate comparisons:

| Dataset / policy | Policy minus fixed |
|---|---:|
| 2026-11-16 controller 4080 / kv-ladder | +0.00667 |
| 2026-11-29 A6000 / kv-width-only | +0.00267 |
| 2026-11-29 A6000 / queue-ladder | +0.01600 |
| 2026-12-02 A100 / kv-switch, contended | −0.01778 |

This does not contradict a seven-percentage-point single-seed claim: the compared summaries aggregate seeds, and the per-seed claim needs its own source. PR #57 itself contains only the diagnostic script and two tests, with no new raw repeated-run evidence. Do not infer a noise ceiling, a validated controller improvement, or noninferiority from this audit.

## Remaining evidence needed

To quantify same-configuration repeatability, pair actual request records by question and seed within each repeated cell, verify prompts/actions/sampling settings and comparable traffic, report seed/block-level outcomes, and distinguish answer changes from deadline misses. If mixed-action runs are retained, label them separately rather than attributing their total gap to noise. The current patch deliberately avoids inventing such raw evidence.

Artifacts: audit.json contains every reproduced row and the five original schema failures. Local code branch: peiyan/review-same-action. Targets the PR #57 branch; no merge performed.

Validation: 24 relevant tests passed (same-action diagnostic plus matched-real-answer suite), including local fake-server integration; initial restricted-environment port errors were resolved by running the same tests with local network permission. The final output-label adjustment also passed all five diagnostic tests. git diff --check passed. Code fix: 8fc39ad. This follow-up packages the review evidence for GitHub.
