# Offline screen of a 1,536-token direct-answer budget

The screen uses the 331 development questions excluded from the new live study. The archived long-generation run has 16 direct answers per question (5,296 samples). A midpoint of 1,536 tokens lies halfway between the two live limits. Each archived generation is evaluated at all three limits.

| Token cap | Completed correct / samples | Mean tokens | Accuracy change vs. 2,048 (points) | Target tokens saved (%) | Correct per token change (%) |
|---:|---:|---:|---:|---:|---:|
| 1024 | 3,498/5,296 | 593.5 | -6.0 [-7.8, -4.4] | +18.9 [+16.2, +21.6] | +13.0 [+8.9, +17.1] |
| 1536 | 3,745/5,296 | 679.5 | -1.4 [-1.9, -0.9] | +7.1 [+5.8, +8.5] | +5.6 [+4.1, +7.2] |
| 2048 | 3,818/5,296 | 731.7 | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] |

The 95% intervals resample questions and keep all 16 generations paired. A correct answer counts when the archived sample reached end of sequence within the cap. The files retain final answers and token lengths, so an earlier usable boxed answer in an unfinished response cannot be recovered. Tokens count up to each cap. Timely accuracy, GPU costs, interference and short final requests require live serving measurements.

[Historical cap-check protocol](../../../tcr_pipeline_full/tcr_pipeline/tcr_results/main/report/nothink_cap_report.md) · [Machine-readable estimates](midpoint-screen.json) · [Reproduce on CPU](screen_midpoint.py) · [Live comparison](README.md)
