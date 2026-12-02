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

## Freezing thresholds

`18_freeze_policy.py` derives the thresholds from earlier matched runs instead of choosing them by hand:

```sh
python 18_freeze_policy.py --runs /absolute/path/matched-run-A /absolute/path/matched-run-B \
  --prefer 1:2048 4:0 --output /absolute/path/new-policy-directory
```

For every target job of a fixed action it looks up KV-cache usage when the job arrived and whether the job finished within the loose target. Jobs are grouped into usage bins of width 0.1. An action is allowed below the start of the first bin whose on-time rate is under 0.90 or that holds fewer than 20 jobs; bins below the lowest well-populated one count as affordable. The output holds `policies.json` (ready for `run --policies`) and `freeze.json` (the rule, the full table, the source runs and their seeds).

The policy must then be evaluated on seeds that are not listed in `freeze.json`.

`--signal waiting` freezes the same kind of ladder on the number of waiting requests instead of KV usage. Arrivals are grouped into doubling bins (0, 1, 2 to 3, 4 to 7, and so on), the same on-time rule applies, and the rules are written as `waiting_at_most`.

## Baselines beside the controller

| Entry | What it is |
|---|---|
| `mix-kv-ladder` | load-blind mixture with the controller's realised shares |
| `queue-ladder` | the same ladder frozen on waiting requests (`--signal waiting`) from the same runs and seeds as `kv-ladder` |
| `kv-depth-only` | `kv-ladder` without its width rung: depth below the KV limit, else `(1,0)` |
| `kv-width-only` | `kv-ladder` without its depth rung: width below the KV limit, else `(1,0)` |
| `hindsight-per-phase` | schedules only, computed by `score`: in each load level, the jobs of the fixed action that did best there, chosen after the outcomes |

`hindsight-per-phase` is an offline reference, not a policy that ran. It sees the outcomes, and it ignores that switching actions at a phase boundary changes the load of the next phase. A controller that comes close to it is tracking load well. A controller that beats it is not evidence of anything beyond noise.

On the 4080 runs the policies were frozen from (seeds 20261116 to 20261118), nearly every target job arrived with no waiting requests: 582 of 600 jobs for `(1,2048)`, whose on-time rate in that bin was only 0.78. The queue was empty when depth was already late. The frozen `queue-ladder` therefore allows width only on an empty queue and never allows depth.

## Rules for a valid comparison

- Thresholds and mixture shares are frozen before the run and copied into the manifest. They must come from earlier runs with other seeds (calibration, profiling, earlier matched runs), never from the run being reported.
- A mixture matched to a controller's realised shares needs those shares first. Take them from a pilot run on other seeds, then run controller and mixture together.
- Every row of a policy cell records the chosen action, the rule that fired and the signal it saw (`policy_reason`, `policy_signal`). `summary.json` lists per policy how often each action and each reason occurred.
- Report the fixed actions, the mixture and the controller together. A controller that matches the best fixed action is not a gain.

## Limitations

- The decision uses load at arrival only. A job admitted while the cache has room can still be caught by a later burst; nothing is cancelled or downgraded mid-flight.
- The signal is up to one sampling interval old, and the controller's own jobs change it.
- The controller does not look at the question. It cannot gain accuracy over the best fixed action; it can only keep extra compute where the server can afford it.

## Tests

`tests/test_load_policy.py` covers rule order, the missing-signal fallback, mixture shares and reproducibility, and runs policy cells end to end against `test_fake_vllm_server.py`.
