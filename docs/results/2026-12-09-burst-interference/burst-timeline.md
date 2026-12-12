# Queue buildup on the two 5.00 reference-load excerpts

The busiest ten seconds on excerpt 4 began 449.84 seconds into the measurement and crossed into interval 10. Those ten seconds contained 206 background requests and 34 MATH requests. In both archived replays the engine reached 128 running requests. The sampled waiting queue peaked at 193 and 191, and remained positive in the bin 38–40 seconds after the start of the burst. Excerpt 3 reached the same 128 running requests, but its waiting queue peaked at 15 in both replays. Its busiest ten seconds contained 121 background requests and 15 MATH requests. [Binned observations](burst-timeline.csv) · [Peak counts by repetition](timeline-summary.json)

On excerpt 4, interval 10 reached background p95s of 45.15 and 45.50 seconds. Eight MATH answers in that interval exceeded 1,536 tokens in each replay. The excess accounted for 3,236 of 264,731 output tokens in the first replay and 3,304 of 267,963 in the second. These counts describe the archived 2,048-token runs. Measuring the shorter cap with the same offers tests its effect on latency and correctness. [Prior request timings](../2026-12-07-burst-margin/timings.csv.gz) · [Prior intervals](../2026-12-07-burst-margin/intervals.csv)

![Offers, completions, running and waiting requests, and background engine queue time on both arrival excerpts](burst-timeline.png)

The shaded bands mark the busiest ten seconds of each excerpt. The dashed line marks the start of interval 10 on excerpt 4. Counts use two-second bins, and the bottom row groups completed background requests by their original offer times. Gaps in that row indicate bins without a background queue measurement. Engine occupancy is the maximum available one-second sample in each bin.
