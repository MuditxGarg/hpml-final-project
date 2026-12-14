# Pressure-qualified known-load switching

## Main finding

The pressure manipulation succeeded and all three matched panels completed. At the prespecified 87-second target deadline, known-load switching matched fixed reasoning (139/180 correct) and exceeded matched random by only two answers (137/180). At the prespecified secondary 30-second deadline, known-load switching retained 139/180 correct, versus 109/180 for fixed reasoning and 128/180 for matched random. This supports further study of deadline-dependent scheduling value, not a universal conclusion that adaptation either wins or fails.

## Qualification and transfer

The rate ladder rejected 4, 6 and 8 requests/s because sampled waiting remained zero. The first passing high rate was 10 requests/s, with low rate fixed at 1 request/s. Its screening and two independent confirmation runs had waiting in 30%, 30% and 26% of high-phase samples; longest positive stretches were 11.07, 14.09 and 5.03 seconds. Every run recovered after the burst and met both background p95 deadlines. All six qualification decisions were independently reproduced from raw timings and telemetry.

Evaluation controls also had waiting in high phases (16–79.6% of samples), versus 0–6% in low phases. One high phase did not reach the screening's 20% fraction, so pressure was not identical across panels, but the earlier all-zero-waiting failure did not recur. All five conditions passed all 12 measured background interval checks. Worst background p95 across intervals: fixed direct12.06s, fixed reasoning18.85s, known-load13.74s, matched random14.54s, all below30s.

## Actual outcomes

| Policy | Correct by87s | Correct by30s | Measured target output tokens | Whole-cell timely deliveries/s at87s |
|---|---:|---:|---:|---:|
| Fixed direct |132/180|132/180|124,309|4.9584|
| Fixed reasoning |139/180|109/180|305,442|4.7484|
| Known-load |139/180|139/180|219,841|4.9089|
| Matched random |137/180|128/180|215,884|4.8830|

Known-load used 28.02% fewer target output tokens than fixed reasoning, but more than matched random. Tokens are not GPU-time attribution. Whole-cell delivery rate includes synthetic background and warmup/drain in the denominator; known-load remained about1.0% below fixed direct on that metric. Do not call it an unqualified efficiency winner.

Against matched random, known-load's87s paired difference was+1.11 percentage points (7 gains,5 losses), with conditional question-bootstrap95% interval[-2.78,+5.00]. Against fixed reasoning it was0 points (9 gains,9 losses), interval[-4.44,+4.44]. The prespecified primary comparison against fixed direct was+3.89 points (9 gains,2 losses), interval[+0.56,+7.78]. These are conditional question-level estimates, not independent server-run confidence guarantees.

At30s, known-load gained+16.67 points versus fixed reasoning (34 gains,4 losses), and+6.11 points versus matched random (15 gains,4 losses). Conditional intervals were[+10.56,+22.78] and[+1.67,+11.11], respectively. The30s known-load-minus-random difference was positive in all three panels: +3.33,+8.33,+6.67 points. This endpoint was specified before the run, but remains secondary; it does not replace the87s primary objective. Intervals are pointwise, not multiplicity-adjusted.

## Interpretation and limits

The observations argue against declaring that adaptive compute generally cannot beat fixed strategies. They suggest a more specific hypothesis: scheduling expensive reasoning into low-load phases may preserve timely correctness when deadlines are tight, while providing little accuracy advantage under a loose deadline. Here knowing the exogenous schedule was useful as a favorable diagnostic, but it is not a deployed controller using only current telemetry. It also is not an optimal dynamic oracle.

Three panels use different questions and seeds on one GPU allocation. Question-level resampling does not capture run-to-run system variation. The180 questions were previously explored, including the prior low-contention study. Background requests force512 output tokens; real production workloads may behave differently. There is only one randomized assignment per panel. The policy mapping, deadlines and qualification rules were frozen, with no outcome-based changes during evaluation.

The next meaningful test would freeze a telemetry-only rule without access to future phases, and evaluate it on new workload seeds/repetitions. Keep87s as the primary endpoint for this completed study. A new confirmatory study may preregister30s as primary, transparently motivated by this secondary finding. No new GPU job has been submitted.

## Execution and evidence

Job14399628 completed normally on ins094, one RTX A6000, in4,460seconds (1h14m20s), including setup and qualification, below the120-minute ceiling. GPU released at20:43:18 America/New_York on December13. There were15 complete policy/control cells and720 real target generations over180 questions. Frozen inputs, event times, question identities and action maps match; no transport error, timeout, drop or censored request occurred. Missing boxed answers count as incorrect. See RESULTS.md, aggregate.json, paired.csv, phases.csv, control-pressure.csv in the parent directory, accounting.json and raw evidence under results/job-14399628.
