# Long bursty-arrival comparison at 10% target work

The earlier four-pair study passed at both 7.00 and 7.12 reference requests/s during 200-second square waves. This experiment repeats the comparison on four separate production arrival excerpts. Freeze the source windows, offered requests, orders and decision rule before running any server. [Midpoint measurements](../2026-12-05-capacity-confirmation/rate-refinement/README.md)

## Arrival windows

Use invocation timestamps from the full first BurstGPT trace, including arrivals whose original response failed. Yuxin Wang and colleagues released these data under CC BY 4.0. Use only relative submission times. The model, prompts and requested background output lengths come from the local L40S study. [BurstGPT data and attribution](https://github.com/HPMLL/BurstGPT/tree/d895a53bb7b8ec137d0d2fe203b335835a78c10a) · [BurstGPT paper](https://doi.org/10.1145/3711896.3737413) · [License](https://creativecommons.org/licenses/by/4.0/)

Divide the ordered source rows into four equal chronological strata. Within each, consider 4,096-row excerpts starting every 512 rows from the stratum start. Map each excerpt linearly to 600 seconds, retaining equal timestamps. The source end is the last whole-second timestamp plus one. Select one excerpt per stratum using seeds 20262010–20262013 from candidates whose busiest fixed 50-second bin is within 0.045 of the target peak-to-mean ratio of 356/(2874/12). Require at least 18 more rows in the busiest bin than the runner-up, at least 70 in the quietest bin, and a busiest fixed 10-second bin at least 1.6 times its mean. This samples bursty traffic with a specified load range. Serving outcomes play no part in selection.

## Matched workloads

Use 45 seconds of identical warmup and twelve consecutive 50-second measurement intervals per server start. Set the 600-second reference background counts to 2,826 and 2,874, with 350 and 356 in the busiest fixed interval. Apportion the other reference offers in proportion to the source counts. These settings preserve the earlier reference mean rates of 4.71 and 4.79 and fixed-interval peaks of 7.00 and 7.12 requests/s before MATH substitution. Report the measured mixed traffic and its rolling peaks separately.

At each rate use three times the prior matched panel's measured background and target counts. Distribute the higher rate's offers by stream proportional to the reference counts. Remove the lower rate's per-stream differences proportionally from those offers. Draw distinct source rows within each interval, keeping their relative timestamps, including ties. Every shared request must have the same arrival time, ID, payload and decoding seed. Use three copies of the prior higher rate's background payload mix. Check that each rate's planned token demand is within 1% of three repetitions of its prior condition and that the estimated target share is within one percentage point of 10%. Grade directly generated MATH answers using the original deadlines and scoring code.

Draw four disjoint level-stratified question panels from the previously rendered capacity and confirmation banks. Reuse of earlier MATH items is intentional. The held-out variable is arrival timing. Use seeds 20262001–20262004. Pair both rates on the same physical L40S with a fresh server per rate. Run 7.00 first in pairs one and four and 7.12 first in pairs two and three. Retain immediate admission, Qwen3-1.7B BF16, the 111,328-token KV cache, the 2,048-token cap and original logging.

## Decision

A rate passes only if **all 48 background interval p95s** are at or below 24.745878 seconds. Measure from the original offer, count failed background requests as infinite latency and use nearest rank. Carry 7.12 forward for this workload family only if it and its matched baseline both pass. Keep every miss and report denominators, worst p95, timely correct targets, whole-server timely deliveries/s, paired outcomes for shared targets and actual token shares. Record any stretch of at least ten seconds with active requests and an unchanged generation counter. A sampling gap over 2.5 seconds breaks a stretch. These four pairs complete the comparison.
