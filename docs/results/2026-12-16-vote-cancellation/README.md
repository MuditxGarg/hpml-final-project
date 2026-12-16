# How much work remains when four direct samples agree?

**Returning an irrevocable vote saved only 3.91% of generated tokens when all four samples started together.** The winner was certain before the last completion in 57.45% of trials, but most tokens had already been generated. Running samples one at a time saved 28.65% of the work at the cost of 2.34 times as many decode rounds. Neither approach established a quality advantage over a fixed mixture at the same cost.

This is a CPU replay of 400 MATH-500 development questions with 16 direct generations each. Each question contributes equally. We included all 43,680 ordered draws of four distinct samples per question, 17,472,000 orders in total. The 100 independent-draft confirmation questions were excluded. [Plan](design.md) · [Estimates and intervals](results.json) · [Per-question sums](questions.csv)

## Wait until the exact answer cannot change

An empty or capped answer consumes tokens but abstains. The most frequent nonempty key wins. Ties go to the lowest sample index, and that sample supplies the actual text. A stop is safe only if **every possible completion of the pending samples returns the same original sample**. For example, if samples 1 and 2 agree, neither of the remaining samples can defeat them. If samples 3 and 4 agree first, the system may need to wait for samples 1 and 2. Two matching votes from those earlier positions could win the tie.

| Direct policy | Accuracy | Output tokens | Work saved vs four | Decode rounds | Correct per 1,000 tokens |
|---|---:|---:|---:|---:|---:|
| One sample | 71.77% | 722 | 75.00% | 722 | 0.994 |
| Two samples | 72.83% | 1,444 | 50.00% | 805 | 0.505 |
| Three samples | 75.97% | 2,165 | 25.00% | 851 | 0.351 |
| Four samples, wait for all | 77.14% | 2,887 | 0% | 882 | 0.267 |
| Four parallel, stop when certain | 77.14% | 2,774 | 3.91% | 793 | 0.278 |
| Four parallel, stop at first repeat | 77.03% | 2,689 | 6.87% | 732 | 0.286 |
| Two batches of two, stop when certain | 77.14% | 2,193 | 24.05% | 1,226 | 0.352 |
| One at a time, stop when certain | 77.14% | 2,060 | 28.65% | 2,060 | 0.374 |

Each active sample generates one token per round in this model. We charge partial work when a sample is canceled. Rounds measure idealized decoding depth. They exclude prefill, scheduling, bandwidth and network time. In particular, a 10.05% reduction in parallel rounds does not imply a 10.05% improvement in GPU throughput.

The exact parallel rule finished after two samples in 34.86% of draws and three in 22.59%. About 49 tokens were saved while two samples were outstanding, and another 64 while one was outstanding. Work savings were 3.91% (95% interval 3.48–4.38%), or 3.14% and 2.07% if cancellation took another 32 and 128 rounds. The first-repeat rule changed the chosen sample in 34.68% of draws. A different sample can still give the same normalized answer. It lost 0.82% of all offers and recovered 0.71% for a net accuracy change of −0.11 points (−0.33 to +0.10).

The parallel rule gained 1.17 accuracy points over always drawing three (0.92 to 1.43). For a stronger control, we chose the best random mixture of the original 25 actions, three additional direct caps and three direct samples at or below the same average cost. The parallel rule trailed by 0.46 points (−2.95 to +0.20), the paired rule by 0.11 (−2.64 to +1.25) and the serial rule by 0.03 (−2.57 to +1.58). Re-selecting the mixture inside each of 10,000 paired question resamples accounts for the reference changing across draws. The strongest fixed action by correct answers per generated token was one direct sample.

The primary rule failed both the 25% output savings target and the positive lower bound against the equal-cost mixture. Every certified policy preserved every representative on this archive. These findings concern direct votes. The [independent-draft live test](../2026-12-16-pressure-resolution/README.md) asks a different question about stopping a thinking stream.

## What could have changed on the recorded clocks?

We examined two December RTX A6000 studies with individual worker durations. Their controllers, arrival rates and deadlines differed. The studies shared 62 eligible questions and a seed. Each time below is measured from the original scheduled offer. Because the start offsets of individual workers were unavailable, we gave every worker the earliest possible start at dispatch. This gives an optimistic bound on how early the answer could have been certain with the same durations and grades. [Timing plan](clocks-design.md) · [Per-lane durations and equivalence classes](clocks.csv) · [Clock bounds](clocks.json)

| Study | Deadline | One direct, observed | Four direct, observed | Four direct, optimistic upper count |
|---|---:|---:|---:|---:|
| [Width ablation](../2026-12-02-controller-width-ablation-a6000/README.md), 62 offers | 13.777 s | 38 | 34 | 35 |
| Same study | 27.554 s | 45 | 44 | 45 |
| [Absolute ladder](../2026-12-02-controller-absolute-ladder-a6000/README.md), 186 offers | 13.144 s | 110 | 89 | 96 |
| Same study | 26.288 s | 129 | 130 | 135 |

Even the optimistic counts stayed below one direct answer at the two tight deadlines. At the loose deadlines, the bound allowed one and five additional successes. The largest possible reductions in summed response latency were 9.11% and 8.71%. In the November diagnostics the corresponding bounds were 32.36% for three idle requests and 10.13% for 12 loaded requests on just three questions. No bound here includes feedback through the queue or changes in sampling after cancellation. A live GPU study of this stopping rule has low priority.

## Reproduce on CPU

The first command uses only the standard library. It counts the 24 possible index assignments to each four-sample subset independently, checks partial work for all three cancellation delays and reconstructs the timing bounds from the compact records. The second calculation uses the [evaluation environment](../../evaluation.md). The optional raw extraction needs the directory containing the two archived December 2 controller runs listed in [the source manifest](clocks.json).

~~~sh
dir=docs/results/2026-12-16-vote-cancellation
python "$dir/verify.py"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python tcr_pipeline_full/tcr_pipeline/vote_cancellation.py --output evaluation-results/votes
cmp "$dir/questions.csv" evaluation-results/votes/questions.csv
python "$dir/clocks.py" --archives "$ORIGINAL_RUNS" --output evaluation-results/vote-times
cmp "$dir/clocks.csv" evaluation-results/vote-times/clocks.csv
~~~

CPU jobs `14457153` and `14457177` computed the estimates and extracted the clocks. Jobs `14457157` and `14457187` tested the rules and independently verified every parallel work total. [Analysis](../../../tcr_pipeline_full/tcr_pipeline/vote_cancellation.py) · [Tests](../../../tcr_pipeline_full/tcr_pipeline/tests/test_vote_cancellation.py) · [Durations](clocks.py) · [Independent checks](verify.py)
