# Frozen A100 switching-load comparison

Does the 60-second KV switch improve the fraction of offered MATH questions answered correctly by 19.145642132 seconds over all three fixed actions while the background rate changes? The earlier A100 study measured light and contended loads in separate cells. Giving those cells equal weight yields 673/900 timely correct answers for the switch and 633/900 for the best single fixed action. Choosing the fixed action using the other two seeds selects one direct answer for all three omitted seeds. The resulting differences are +4.67, +4.67 and +4.00 percentage points. These observations motivate a prospective comparison. [Earlier measurements](../2026-12-02-controller-v3-a100/summary.json)

## Workload and comparisons

Use the original Qwen3-1.7B BF16 revision, vLLM configuration, one A100 SXM4 40 GB, 55,664 cache tokens, and the original 350 background prompts. Use the saved calibration at 3.9639901678653438 and 7.318135694520635 requests/s. Use the original switch without fitting it again. Its fallback is one direct answer and its depth threshold on mean KV usage is 0.4838. [Calibration](../2026-11-30-cross-gpu/evidence/calibration-a100.json) · [Policy freeze](../2026-12-02-controller-v3-a100/protocol/freeze.json)

Each seed has a 220-question panel new to the A100 controller comparison. Select 660 questions proportionally by MATH level from the original test split in the pinned PRM800K MATH source, excluding MATH-500 and duplicate question texts. The three panels are disjoint. Excluding all other serving campaigns as well left only 172 eligible test questions in the CPU preparation check. Retain the test population and report overlap with earlier L40S target identities. Selection uses identities and levels before looking at outcomes. Gold answers are used for scoring. Backgrounds retain the original MATH-500 prompt pool. Input receipts record source files, hashes, panel identities, reference lengths, the policy and expected trace and order digests.

Replay a 60-second warmup at the opening rate and two 300-second measurement phases, once in each order. Offer 110 evenly spaced targets in each measurement phase. This gives 0.367 targets/s, close to the previous A100 target density of 5% of the contended rate. Use serving seeds 20262411, 20262412 and 20262413. Each block compares a background-only control, one direct answer, four direct samples, one deep answer and the frozen switch. Shuffle cell order using the existing matched runner. All four target arms receive identical timestamps, prompts, question order and decoding seeds within each block. The design takes 30 cells across six blocks, with five hours of measurement plus warmup, drain and setup.

## Decision

Count every offered question, including the transition. Timeouts, missing answers and late answers score zero. Within each phase order compare the switch to each fixed action over the full 600 seconds. Resample matched question identities within each panel, keeping the four arms together, for 10,000 draws with seed 20262414. Superiority requires all six lower paired 95% confidence bounds above zero. Report each panel separately as well. The intervals condition on the observed arrival traces. Publish background p95, preemptions, GPU power checks and timely correct answers per attributed GPU-second alongside timely accuracy. Efficiency comparisons use the single direct answer as a reference.

On a pass, preserve each block's number of depth choices and randomize which targets receive them on the same trace. On a miss, inspect switch decisions and late targets around each transition before trying another threshold. Preserve all attempts and the original sampled telemetry.

## Execution

The A100 report points to issue #44. Reuse an existing matching run if its inputs, schedules, controller and hardware can be verified. The experiment directory contains the registered workload when prepared. The command below regenerates the input bundle from the archived prompt file and pinned data source.

```sh
python cluster/a100_switching_study.py prepare --source "$PRM_DATA" --prompts "$PROMPTS" --assets "$ASSETS" --out "$INPUTS"
```

For the existing GCP launcher, place the bundle under `inputs/a100-switching` in the study bucket. Use the current study commit as a Git bundle, `latte-task=matched`, `latte-expect-gpu=A100-SXM4-40GB`, `latte-kv-bytes=6384689000` and `latte-expect-kv=55664`. Give each panel its own `latte-out=a100-switch-SEED` and use its `matched-SEED.args` file for the multiline `latte-args` metadata. The original launcher records hardware per session, resumes interrupted matched runs and stops the VM at the session deadline. [GCP instructions](../../cluster-runs.md#google-cloud-vms-a100-l4)

After collecting the three complete `a100-switch-SEED-matched` directories under one runs directory, score them with the pinned symbolic grader.

```sh
python cluster/a100_switching_study.py decide --inputs "$INPUTS" --runs "$RUNS" --output "$RUNS/decision.json"
```
