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
- A probabilistic mixture can use action shares measured on separate pilot seeds. The quota comparison fixes a common short-action count for both routers before either one serves a target.
- Every row of a policy cell records the chosen action, the rule that fired and the signal it saw (`policy_reason`, `policy_signal`). `summary.json` lists per policy how often each action and each reason occurred.
- Report the fixed actions, the mixture and the controller together. A controller that matches the best fixed action is not a gain.

## Question-aware ladder (`qkv-ladder`, v2)

A `threshold` rule may also require `score_at_least`. The question's frozen score must then be at least the limit. The score comes from the policy's `scores` map, for example an out-of-fold probe estimate of what thinking adds. A question without a score never meets the condition.

`freeze_question_ladder.py` sets that limit on the labelled questions outside the test cohort. It writes `qkv-ladder` together with `qkv-ladder-random`, a control that flags the same number of cohort questions at random. If `qkv-ladder` does not beat the random control, the probe adds nothing beyond answering some questions fast.

## Smoothed switch (`kv-switch`, v3)

`read_signal` also returns `kv_mean`, the mean KV usage of the successful samples in the 60 s (`KV_MEAN_WINDOW_S`) up to the newest one. The condition `kv_mean_below` reads it.

```json
{"kind": "threshold", "name": "kv-switch", "fallback": "1:0",
 "rules": [{"action": "1:2048", "kv_mean_below": 0.4838}]}
```

**Why it has two actions and a smoothed signal.** These are findings of the cross-GPU study and the KV-saturation test:

- **Width is never the best action.** At the light rate, depth `(1,2048)` is best or tied on every GPU tested. Under contention, `(1,0)` ties or beats width.
- **Width collapses where the background fills the KV cache.**
- **Under contention, every extra-compute action takes the background's on-time share far below that of `(1,0)`.**
- **One instantaneous KV reading is noisy.** Under contention, `kv-ladder`'s readings mostly fell between its 0.5 and 0.8 limits, so it gave width to about two thirds of contended jobs. A 60 s mean separates the light and contended rates of each GPU almost completely.

**Freezing.** `freeze_kv_switch.py` sets the limit from the machine's calibration alone, with no target data. The limit is the midpoint of the mean KV usage measured at the calibration's light rung and at its contended rung. That gives 0.3721 on the 4080, 0.3617 on the A6000, 0.4838 on the A100, and 0.6425 for Qwen3-8B on the A6000.

```sh
python freeze_kv_switch.py --calibration CAL/calibration.json --base-policies BASE/policies.json --output NEW_DIR
```

**Checks and tools.**

- `switch_sensitivity.py` replays logged cells. It gives the share of jobs a switch would send to depth for other windows and limits.
  - It also replays the live `kv-switch` decisions from the logged samples. Every decision of the A100 and A6000 runs matched.
- `background_harm.py` reports the background on-time shares per entry against the block control. It supplies rule S2 of the v3 protocol.

**What it cannot do.** Under one constant rate it can at best equal the best fixed action at that rate. Its value is that it needs no knowledge of the current load, which only a changing load can show. When the rate changes it reacts with up to about a minute of lag.

## Limitations

- The decision uses load at arrival only. A job admitted while the cache has room can still be caught by a later burst; nothing is cancelled or downgraded mid-flight.
- The signal is up to one sampling interval old, and the controller's own jobs change it.
- The feedback rules use arrival-time server signals. A different budget can change both the eventual answer and its arrival time. The serving report scores eventual correctness and correctness before each deadline separately.

## Tests

`tests/test_load_policy.py` covers rule order, the missing-signal fallback, mixture shares and reproducibility, and runs policy cells end to end against `test_fake_vllm_server.py`. `tests/test_queue_routing.py` covers quota decisions, telemetry, balanced crossover orders and hardware-calibrated arrival schedules.
