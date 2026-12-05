# Load-adaptive controller

The first optimisation of the project: instead of one fixed action `(N, B)` for every question, a policy picks the action of each target job when it arrives, from the server's current load. It runs inside the [matched real-answer comparison](matched-real-answers.md), next to the fixed actions and on the same traces, so it is compared on equal terms.

The logic is in `load_policy.py`. `15_matched_real_answers.py run --policies policies.json` adds one cell per policy to every block; `score` reports each policy like an action.

## Why the signal is KV-cache usage

The [profiling pass](profiling-pass.md) showed that expensive actions hurt everyone when the KV cache fills: preemptions and a waiting queue start within seconds of usage reaching 0.99. GPU utilisation reads 97 to 99% at every load and carries no information. So the controller reads KV-cache usage and the number of waiting requests from `/metrics`.

## Policies

A policy file is a JSON list. Each policy gets its own cell.

```json
[
  {"kind": "threshold", "name": "kv-ladder", "fallback": "1:0",
   "rules": [{"action": "1:2048", "kv_below": 0.5, "waiting_at_most": 0},
             {"action": "4:0", "kv_below": 0.8}]},
  {"kind": "mixture", "name": "mix", "shares": {"1:0": 0.5, "1:2048": 0.5}}
]
```

- **`threshold` (load-adaptive).** Rules are tried in order; the first whose conditions all hold gives the action, otherwise the fallback. Conditions: `kv_below`, `waiting_at_most`, `running_below`. The signal is the newest successful server sample of the cell (sampled every `--metrics-interval`, default 1 s). With no sample, or one older than `max_signal_age_s` (default 5), the policy takes the fallback: it never assumes an expensive action is affordable.
- **`mixture` (load-blind baseline).** A fixed share of jobs per action, assigned by a hash of the policy name, block seed and question. The assignment ignores load and is identical at every background rate. A mixture with the shares the controller ended up using separates "reacting to load" from "using this blend of actions".

The numbers in the example are placeholders, not recommendations.

### Fixed token caps and early final answers

A policy can use `1:0+cap@1024` to request one direct response capped at 1,024 generated tokens. The runner scores the last usable boxed answer and records a missing answer if the response supplies none. The standard `1:0` action allows 2,048 generated tokens. Both actions stop at the model's natural end of sequence.

Within a policy, `1:0+final@1024` requests one non-thinking answer with an initial limit of 1,024 output tokens. If generation hits that limit without a usable boxed answer, the runner appends a final-answer cue to the original prompt and returned token IDs. It allows up to 48 tokens of greedy decoding under the same request deadline and charges both stages. An existing boxed answer is returned immediately. An early EOS without a box keeps the usual missing-answer grade.

Both action strings work in threshold rules, fallbacks and mixtures. A one-entry mixture with share 1 applies its action to every target. Raw samples retain the stages actually requested and their token charges. Early-final samples also record the `final_requested` flag. Scored rows record the selected variant in `chosen`.

The three-budget study assigns each fixed action to its own live cell and replays the same target and background arrivals in every cell. This measures the incremental contribution of the short final request under load. [Experiment design](results/2026-12-02-cap-ablation-a6000/design.md)

### Matching the number of short answers exactly

The `quota` policy accepts `standard`, `limited` and a `limited_count` for each matched cell. The queue mode prefers the shorter action when the latest server sample has a waiting request or the signal is over five seconds old or missing. With an empty queue it prefers standard. When only one budget has assignments left, it uses that budget for the remaining targets. The harness records the decision index, signal, selected action and any override. A repeated decision for the same question returns its original assignment.

The blind mode selects the same number of short answers by sorting a seeded hash of the scheduled question IDs before the first target. This gives both routers exactly 16 short answers among 48 offers in the congestion study, so their comparison tests whether the timing of the shorter budget helps. The quota uses the known batch size of a replay experiment. [Policies](results/2026-12-03-queued-midpoint/policies.json) · [Serving design](results/2026-12-03-queued-midpoint/design.md)

## Freezing thresholds

`18_freeze_policy.py` derives the thresholds from earlier matched runs instead of choosing them by hand:

```sh
python 18_freeze_policy.py --runs /absolute/path/matched-run-A /absolute/path/matched-run-B \
  --prefer 1:2048 4:0 --output /absolute/path/new-policy-directory
```

For every target job of a fixed action it looks up KV-cache usage when the job arrived and whether the job finished within the loose target. Jobs are grouped into usage bins of width 0.1. An action is allowed below the start of the first bin whose on-time rate is under 0.90 or that holds fewer than 20 jobs; bins below the lowest well-populated one count as affordable. The output holds `policies.json` (ready for `run --policies`) and `freeze.json` (the rule, the full table, the source runs and their seeds).

The policy must then be evaluated on seeds that are not listed in `freeze.json`.

## Rules for a valid comparison

- Thresholds and mixture shares are frozen before the run and copied into the manifest. They must come from earlier runs with other seeds (calibration, profiling, earlier matched runs), never from the run being reported.
- A probabilistic mixture can use action shares measured on separate pilot seeds. The quota comparison fixes a common short-action count for both routers before either one serves a target.
- Every row of a policy cell records the chosen action, the rule that fired and the signal it saw (`policy_reason`, `policy_signal`). `summary.json` lists per policy how often each action and each reason occurred.
- Report the fixed actions, the mixture and the controller together. A controller that matches the best fixed action is not a gain.

## Limitations

- The decision uses load at arrival only. A job admitted while the cache has room can still be caught by a later burst; nothing is cancelled or downgraded mid-flight.
- The signal is up to one sampling interval old, and the controller's own jobs change it.
- The feedback rules use arrival-time server signals. A different budget can change both the eventual answer and its arrival time. The serving report scores eventual correctness and correctness before each deadline separately.

## Tests

`tests/test_load_policy.py` covers rule order, the missing-signal fallback, mixture shares and reproducibility, and runs policy cells end to end against `test_fake_vllm_server.py`. `tests/test_queue_routing.py` covers quota decisions, telemetry, balanced crossover orders and hardware-calibrated arrival schedules.
