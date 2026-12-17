# LATTE classroom demo

Open **index.html** in Chrome after extracting the whole folder. Keep replay.html and data/replay-data.js beside it in their original locations. The comparison and replay work offline without a server, internet access or GPU. Use 80% browser zoom on a small projector.

## 45-second walkthrough

**Start on A100 / Light load.** “We replayed matched traffic separately for each policy. We count how many of the same 150 questions each one answered correctly within about 19 seconds. Under light load, deep reasoning and KV-ladder tie at 114.”

**Click Busy load.** “Now 144 deep answers miss the deadline. Direct becomes the strongest fixed option at 96. KV-ladder uses cache occupancy to choose between deep reasoning, voting and a direct answer. It gets 108 in this trace.”

**Click Replay this load.** “The blue area shows cache use. Red marks show late answers. Watch how many accumulate on the deep reasoning row.”

**Click Compare loads.** “Across both A100 seeds, the advantage shrinks to 1.67 percentage points. The 95% interval runs from minus 2 to plus 5.67 points, so we cannot claim a reliable win.”

## If asked

- The comparison uses seed 20261301 from the cross-GPU study. Each row runs separately. Switching the load selects another recording. It does not change a live server mid-run.
- Each GPU has its own deadline. Peak queue is the maximum sampled number of waiting requests. Wrong answers that arrive on time count in neither the correct nor late column.
- All-seed differences and paired intervals come from the bundled cross_gpu summary. Counts per deadline do not establish a gain per GPU-second. Keep this KV-ladder comparison separate from KV-switch and the 30 s deadline study.
- Replay also contains separate cache-size and switch experiments. Compare loads returns to the standard four-GPU study.
- If playback stalls, use the time slider or return to index.html. The separate live.html requires the live_demo.py server and a provisioned vLLM backend. Do not open live.html as the offline demo.

[Study details](../docs/results/2026-11-30-cross-gpu/) · [Live server instructions](../tcr_pipeline_full/tcr_pipeline/live_demo.py)
