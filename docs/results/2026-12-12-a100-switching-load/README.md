# Status of the counterbalanced A100 experiment

The prospective 300-second-phase comparison is prepared. The team’s historical light-first run was recovered from W&B during preparation. With 205-second phases it delivered 535/750 timely correct for the switch and 533/750 for one direct answer, with substantial uncertainty around the difference. The immediate follow-up used the archived phase counts and KV telemetry. The longer phases, reversed order and independent A100 panels remain available for replication. [Historical results and transition analysis](../2026-12-02-a100-switching-load/README.md) · [Prospective design](design.md)

The ZIP expands to `a100-switching/`, ready for the existing matched runner. Its SHA-256 is `bc2f1c563a7914406bb8bdbb750ebbf9a14363f4df35202db854d242496d691e`. It contains the frozen calibration, policy, offline gold, three argument files and the expected hashes of all six traces and cell orders. [Registered inputs](inputs.zip)

| Serving seed | Question count | Previously used as L40S targets |
|---:|---:|---:|
| 20262411 | 220 | 208 |
| 20262412 | 220 | 215 |
| 20262413 | 220 | 209 |

All 660 questions are distinct, outside MATH-500 and new to the A100 controller study. CPU preparation retained the pinned test split after finding only 172 eligible questions unused in every earlier campaign. An initial CLI check caught whole-second times serialized as integers in the expected trace hashes. Matching the runner’s floating-point representation preserved the questions, timestamps, selection seed and cell orders. The final CPU input-preparation job was `14385308`.
