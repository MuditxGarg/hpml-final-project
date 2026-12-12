# Three-figure presentation notes

## 1. A shorter fixed budget can help, but the benefit is workload-dependent

Use `figures/01_observed_budget_quality.png` (vector PDF also available).

“Here we use actual paired generations. A 1,536-token cap saved about 4–9% of target tokens. That barely changed whole-server throughput in several settings, but improved it by 7.1% in the separate sustained-queue experiment. The accuracy intervals remain wide enough to allow some harm. This motivates separating target-token savings, serving throughput, answer quality and SLO compliance.”

## 2. The controller has little direct output work to manipulate

Use `figures/02_selection_headroom.png`.

“This is a new offline diagnostic, not a live policy result. Only about 11% of fixed-run targets actually exceeded 1,536 tokens. Even a hindsight selector, under the same one-third quota, removes just 0.66% or 1.27% of total server output. The actual queue assignment covers only part of that tail. Both the action's influence and the selector's accuracy matter, but these token fractions do not bound GPU or throughput gains.”

## 3. Stronger actions need a quality check before another controller

Use `figures/03_budget_exposure.png`.

“Lowering the cap exposes more work, but also more correct full responses. At 512 tokens, about 20–24% of all target offers have a correct full answer longer than the cap. We are not saying those answers would all be lost: we do not have their answer positions here. The next hypothesis must establish the action's quality/cost tradeoff before optimizing which requests receive it.”

## Likely questions

- **Have we proved load-aware routing cannot work?** No. We measured poor results for the tested selectors and limited removable output for one action/workload family.
- **Can we call 1.27% a compute-savings upper bound?** No. It is only the fixed-trace output-tail maximum under a stated selection quota, not a GPU-time or throughput bound.
- **Why do real policy savings differ from the tail estimate?** Serving a different policy changes batching and can change response sequences. We keep real run outcomes separate.
- **Does correct-exposed equal quality loss?** No. A correct answer may appear before the output ends; the summary table does not show its position.
- **Did we run additional experiments?** No GPU inference. This is new offline analysis of committed paired serving data, with scripts and preserved inputs.
