# Two L40S replicas on the hardest burst, first repetition

**Two replicas met all 12 background deadlines in this run. Timely correct MATH answers per active GPU-hour fell 48.2%.** Job `14345111` completed the first pair. The [registered decision](../2026-12-12-replica-validation/design.md) requires a second, reversed-order pair from `14345112`. This interim analysis has no role in opening the four reserved windows.

Both arms received the same 1,886 background offers and 296 MATH questions at the original times on excerpt `old-4`. The reference peak was 5.00 requests/s and the MATH generation cap was 2,048 tokens. The single replica ran first. Both arms used the same first physical device. [Original design](../2026-12-09-burst-interference/design.md) · [Interval measurements, paired estimates and input hashes](first.json)

| Measured outcome | One replica | Two replicas |
|---|---:|---:|
| 50-second intervals with background p95 ≤ 24.746 s | 11/12 | 12/12 |
| Worst background p95 | 45.58 s | 18.67 s |
| Background offers on time | 1,691 | 1,886 |
| Peak requests waiting | 190 | 11 |
| Timely correct MATH | 178 | 183 |
| Eventually correct MATH | 188 | 183 |
| Cell wall time | 659.04 s | 654.45 s |
| Active GPU-seconds | 659.04 | 1,308.89 |
| Reserved GPU-seconds during the cell | 1,318.07 | 1,308.89 |
| Timely correct MATH per active GPU-hour | 972.33 | 503.33 |
| Timely correct MATH per reserved GPU-hour | 486.16 | 503.33 |
| All timely deliveries per active GPU-hour | 10,209.46 | 5,690.61 |

All 195 late background offers occurred in interval 10. One replica returned 38 of 233 on time. Two returned all 233. Engine queue p95 in that interval fell from 27.46 s to 1.96 s. Client dispatch p95 was below one millisecond for both arms. Individual latency percentiles cannot be summed to reconstruct the end-to-end percentile. There were no transport failures or preemptions.

Active time counts the replicas running during each measured cell. Both arms reserved two devices for the paired experiment, including the idle second device in the first arm. Reserved time here covers the cells only and excludes setup between them. Adding a replica helped absorb the burst, but a gain of five timely correct answers at this fixed demand did little to offset nearly double the active compute.

## Paired answers

Rows show one replica and columns show two. A late answer here is correct but missed its deadline. Wrong includes all incorrect answers.

| One replica ↓ / Two replicas → | Timely correct | Late correct | Wrong |
|---|---:|---:|---:|
| Timely correct | 162 | 0 | 16 |
| Late correct | 8 | 0 | 2 |
| Wrong | 13 | 0 | 95 |

Eight of ten late correct answers became timely. Thirteen previous errors became timely successes, while 16 timely successes became errors. Comparing the same 296 questions gives **+1.69 percentage points** for timely accuracy (95% interval −2.36 to +5.74) and **−1.69 points** for eventual accuracy (−5.41 to +2.03). The original reporter used 10,000 paired question resamples with seed 20262309. Enumerating the empirical paired difference distribution gives the same endpoints. This captures variation over questions conditional on this run. It cannot estimate run-order effects or variation across bursts.

The lower endpoint for eventual accuracy in this first pair is below −5 points. The registered test pools both repetitions by question, requires both lower endpoints to reach −5 points, and requires two replicas to pass all 24 background intervals. A final conclusion must use the original audit and independent verification. Treating the repeated questions as independent would change the test.

## Reproduce on CPU

The first command checks the published counts, the transition matrix, time accounting and paired intervals with the Python standard library. For the full raw audit, set `ORIGINAL_RUN` to the archived `burst-interference-20261209T190100Z` directory containing the parent protocol, frozen source, traces and raw job files. Use the [evaluation environment](../../evaluation.md) and a fresh output file outside the archive.

~~~sh
dir=docs/results/2026-12-16-replica-interim
python "$dir/verify.py"
python "$dir/replay.py" --root "$ORIGINAL_RUN" --output evaluation-results/replica-first.json
cmp "$dir/first.json" evaluation-results/replica-first.json
~~~

CPU jobs `14456811` and `14456962` independently read the completed pair with the [original reporter](../../../cluster/report_burst_interference.py). All shared interval, count and paired statistics agreed. Job `14457117` checked the [public summary](verify.py). The [read-only replay](replay.py) verifies the protocol digest, requests, clocks, grades, common device and complete pair. It writes only a provisional summary and does not invoke the registered gate.
