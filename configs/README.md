# Configurations

| File | Used for |
|---|---|
| `experiment.env` | Model, server limits, cohort and seeds read by `scripts/` |
| `hardware.example.json` | Hardware record every run needs; copy it to `data/hardware.json` and describe your machine |
| `policies-kv-ladder-4080.json` | `kv-ladder` and the fixed mixture, three-seed RTX 4080 run |
| `policies-v2-v3-a100.json` | Queue-based ladder and `kv-switch`, A100 constant-load run |
| `policies-kv-switch-a100.json` | `kv-switch` alone, A100 request-limit study |

Thresholds are frozen per machine. On other hardware, calibrate first and derive new thresholds with `18_freeze_policy.py`
(see `docs/load-adaptive-controller.md`); do not reuse these across GPUs.
