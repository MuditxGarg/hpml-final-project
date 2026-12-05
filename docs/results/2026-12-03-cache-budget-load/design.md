# Cache capacity and output budgets across three loads

The previous mixed-traffic check found a large cache benefit in one ordered replay and still missed the background deadline in three of four quarters. This experiment varies cache capacity and output budget independently. [Previous measurements](../2026-12-03-queued-midpoint/mixed-cache/README.md)

## Workload and assignments

Use four disjoint panels of 48 original MATH test questions. Exclude MATH-500 and all 480 questions in the previous congestion study by ID and normalized problem text. Draw the panels proportionally by difficulty with selection seed 20261500. Use serving seeds 20261501 through 20261504 and reuse each panel, its target arrival slots and its generation seeds at every load and in every condition. Background requests use the previous empirical output-length distribution and prompt pool.

Each cell has a 45-second light warm-up followed by two cycles of 50 seconds of pressure and 50 seconds of recovery. Offer 12 real target requests per quarter. Per 50-second pressure/recovery quarter, offer 200/69 background requests at low load, 300/104 at medium load and 399/138 at high load. Thin each panel's high-load trace by seeded sampling to generate nested lower loads. Preserve arrival times and payloads of retained requests and use identical warm-up traffic within a panel.

Each panel and load runs all four combinations of 55,664 or 111,328 KV-cache tokens and a fixed 1,536- or 2,048-token direct answer. A fresh server starts for each cell. The four conditions rotate in a balanced Williams order across panels at each load, so each appears once in each position and follows each other condition once. Interleave panels and rotate loads between rounds. Count a block as matched only when all four conditions finish on one physical GPU. Retain interrupted work separately. Planned totals are 48 cells, 192 questions, 2,304 target offers and 192 background latency checks.

Use the pinned BF16 Qwen3-1.7B model, L40S, 128 maximum concurrent sequences and the previous absolute 24.745878-second deadline. Use measured offers in each quarter for the failure-aware nearest-rank p95. Failed offers occupy the infinite tail. Primary operational endpoints are all-quarter background deadline compliance and whole-server goodput, counting timely correct answers and timely background deliveries per wall-second of cell telemetry, including warm-up and drain. Report timely and eventual correct answers, output tokens, on-time background counts, preemptions, memory use and energy per timely delivery.

## Interpretation

At each load and budget compare doubled versus original cache. At each load and cache size compare 1,536 versus 2,048. Report full per-panel differences and their range. Use paired question resampling within panels for accuracy intervals conditional on these traces. Four independent panels give limited information about new workloads. Report any change in the cache effect by load and budget. Evaluate each load separately.

Call a configuration deadline-feasible at a tested load only if all 16 background quarters pass and all four panels finish. List the highest tested feasible pressure rate alongside any failures at lower rates. For a shorter-budget recommendation at a given load, require deadline feasibility, a positive aggregate goodput difference versus 2,048 at the same cache, and a 95% lower bound on both timely and eventual accuracy differences of at least −5 percentage points. Keep 2,048 as the reference wherever the data do not resolve that choice. The three rates identify tested operating points. Locating the exact saturation threshold would require more rates.
