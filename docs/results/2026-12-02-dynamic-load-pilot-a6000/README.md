# Changing-load development pilot on RTX A6000

The frozen KV controller completed the live light–contended–light pilot, but did
not beat cheap inference on correct on-time answers per attributed GPU-second.
This is development evidence for the subsequent width-removal experiment.

One serving seed covered 50 questions and six matched conditions: 250 scored
target decisions, plus a background-only control. Every condition replayed the
same background and target schedule. Fresh calibration selected light/contended
rates of 1.8666/3.4665 requests per second and tight/loose latency targets of
13.251/26.503 seconds. Serving used the pinned Qwen3-1.7B revision, BF16,
55,664 KV-cache tokens, and one A6000.

| Condition | Correct within loose / 50 | Correct within loose / attributed GPU-s | Background p95 (s) | Preemptions in measurement window |
|---|---:|---:|---:|---:|
| Cheap `(1,0)` | 29 | 1.730 | 17.119 | 0 |
| Depth `(1,2048)` | 33 | 1.006 | 18.810 | 10 |
| Width `(4,0)` | 33 | 0.564 | 21.712 | 389 |
| KV controller | 36 | 0.997 | 20.753 | 241 |
| Historical load-blind mixture | 35 | 0.783 | 18.586 | 0 |
| Background only | — | — | 15.345 | 0 |

The controller's correct-within-loose fraction exceeded cheap by 0.14
(paired question-bootstrap 95% CI 0.04 to 0.24). Its attributed efficiency was
lower by 0.732 correct on-time answers/GPU-s (95% CI −1.352 to −0.281).
Improved answer quality therefore did not establish the project's efficiency
claim. Intervals are pointwise and reflect only this cohort and serving seed.

The controller chose depth 35 times, width nine times and cheap six times.
Preemptions accumulated during the contended phase. This motivates testing the
specific removal of width; it does not establish causation from this pilot.
The [completed follow-up](../2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md)
froze a two-action controller and a 70% depth / 30% cheap mixture before
evaluating another cohort. Its one completed seed improved efficiency over the
old controller, but cheap inference still won.

All 732 measured background requests in every cell completed within the loose
target. No target transport failures or power-state warnings occurred. No-answer
cases remain in the target denominators: cheap six, width one, controller two,
depth zero and mixture zero. GPU attribution is proportional to generated-token
share of whole-cell wall time; prompt processing is not separately attributed.

GPU job 14224717 completed successfully in 4,235 seconds. Setup attempt 14224636
failed after 15 seconds because PyTorch returned a bare UUID while NVML required
the `GPU-` prefix; the launcher now normalizes it, with regression coverage.
Combined allocation time was **4,250 seconds (1 h 10 m 50 s)**. Both jobs ended.
The controller width ablation used a separate allocation.

Read the [transition-phase audit](TRANSITIONS.md), [generated measurements and figures](MEASUREMENTS.md),
[all intervals and cell metrics](summary.json), [scored target records](scored.jsonl),
[calibration](calibration.json), [hardware](hardware.json), [policies](policies.json),
[execution/source hashes](execution.json), [job accounting](job-accounting.txt),
and [raw evidence references](sources.json).

The separate [nested probe evaluation](../2026-12-02-probe-evaluation/README.md)
uses historical modeled SLOs of 20.7/41.4 seconds. Those are not the freshly
calibrated live latency targets above.
