# Generation pause in the 7.25 requests/s run

Both deadline misses at 20% target work and 7.25 reference requests/s occurred on panel 20261701. Its first pressure interval had a background p95 of 41.03 seconds. The next recovery interval reached 37.14 seconds. The remaining 14 intervals met the 24.75-second deadline. [Per-interval measurements](quarters.csv) · [Registered decision](README.md)

From 46.27 to 68.39 seconds after monitoring began, vLLM reported 35 running requests and an unchanged count of 126,155 generated tokens across 23 consecutive samples. All 22 GPU samples in that span recorded 0% utilization. The first pressure interval started at 45 seconds. The p95 client dispatch delay was under one millisecond in both missed intervals, and the server queue later reached 157 waiting requests. The cause of the generation pause remains open. [Generation counters and GPU utilization](generation-progress.csv) · [Request timestamps](request-timing.csv.gz) · [Raw telemetry hashes](raw-sources.json)

We investigated the pause after seeing the latency results. For all 24 new runs and the eight original 7.50 runs, we checked for consecutive telemetry samples with running requests and an unchanged generation counter during the 200-second measurement. A gap over 2.5 seconds between samples interrupted the check. No other run showed a pair of qualifying samples. The registered result includes both missed intervals. [Diagnostic code](../../../cluster/check_generation_progress.py) · [Earlier experiment](../2026-12-04-admission-pacing/README.md)

Replay this exact workload across fresh server starts with engine-step and host CPU timing. Then confirm 7.00 at both shares and 7.25 at 10% on new workload panels before using them as operating limits.
