# Testing a 7.12 requests/s peak at 10% target work

The fresh confirmation met the 24.745878-second background p95 deadline in 16/16 intervals at 7.00 requests/s and 13/16 at 7.25. This follow-up chooses 7.12 after those results and specifies the comparison before launching its servers. [Parent measurements](../measurements.md)

Compare the 7.00 baseline with 7.12 across four new arrival and decoding seeds, 20261901–20261904. Pair each seed with one of the four previous 300-question pools in order. Shuffle each pool with its new seed and construct both rates from the same master arrival stream. The questions are reused. The arrival patterns and generation seeds are new. At 7.00 the master has 350 pressure and 121 recovery background requests per 50-second interval. At 7.12 it has 356 and 123 (2.46 requests/s in recovery). Use the same 10% planned target work, 709.3125-token cost estimate and original-offer accounting at both rates.

Run both rates on the same L40S per pair with a fresh server for each rate. Run the baseline first in pairs one and four and the midpoint first in pairs two and three. Keep immediate admission, the 111,328-token cache, fixed 2,048-token target cap, original logging, 45-second warmup and four alternating 50-second intervals. Retain generation and GPU counters.

A rate passes if all 16 interval background p95s meet the deadline. Include every background offer, count a failure as infinite latency, and use nearest rank. Treat 7.12 as a candidate for a longer test only if both it and its matched baseline pass. Report worst p95, timely correct targets, whole-server timely deliveries per second and any missed interval or active generation pause of at least ten seconds. End the rate search after these four pairs.
