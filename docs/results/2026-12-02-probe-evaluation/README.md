# Recovered-feature nested evaluation and feasibility audit

The completed 500-question nested evaluation provides no clear, consistently
feasible advantage for the success probe over the simpler baselines. This is an
offline estimate from finite trace labels and a token-cost surrogate; it does
not measure live correct answers per GPU-second.

The audit reused the completed evaluation. It did not regenerate features,
refit models, or choose new operating points. All 500 questions appear exactly
once across the five outer test folds, and each fold's training and test IDs are
disjoint. Layers, regularization and operating points were selected inside the
training folds.

| Audit across 64 SLO/load/policy settings | Settings |
|---|---:|
| Feasible in all five folds | 19 |
| Pooled estimate feasible, but individual folds fail | 10 |
| Unavailable in some folds | 20 |
| Pooled predicted SLO violation | 12 |
| Outside calibration domain | 3 |

Across 44 prespecified paired comparisons, **none** has both a positive lower
95% accuracy bound and feasibility for both policies in every fold. These are
pointwise intervals, conditional on fitted folds, trace labels and cost curves.

For the 41.4-second modeled SLO at load 0.8, the probe's expected accuracy is
0.789, compared with 0.786 for the fixed mixture: difference +0.0026, 95% CI
−0.0089 to +0.0141. The probe is feasible in every fold there. At load 1.0,
probe accuracy is 0.779 versus the mixture's 0.769, but the probe has one violating
fold and the mixture has two; their pooled feasibility must not be presented as
a reliable constraint-qualified win. At the tight 20.7-second SLO, most higher
load settings have no feasible selected policy.

The feature archive contains 500 × 8 × 2,048 FP16 vectors, regenerated with eager
attention on an A6000. It differs from the original RTX4080 BF16 extraction.
The extraction command explicitly requested model revision
`70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`; the model configuration did not expose
a commit hash, so the original feature manifest's `model_revision` remains null.
The raw manifest is preserved, and the requested revision is recorded separately
in the audit. The live experiments use BF16 serving.

This audit motivated the [controlled live width ablation](../2026-12-02-controller-width-ablation-a6000/INTERPRETATION.md),
whose one completed seed improved the old controller but did not beat cheap
inference. A later learned router needs a stronger signal of question-dependent
benefit and a cost model validated on actual mixtures. Existing full-dataset
exploration also means that corrected nesting does not turn MATH-500 into an
untouched benchmark.

See the [complete evaluation report](REPORT.md), [original results](results.json),
[audit](audit.json), [per-fold feasibility table](fold-feasibility.csv),
[original feature manifest](feature-manifest.json), and [source hashes](sources.json).
The historical 20.7/41.4-second modeled targets are separate from the new live
A6000 calibration targets.
