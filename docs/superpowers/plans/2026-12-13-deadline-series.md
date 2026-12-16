# Execute bounded deadline-adaptation series

1. Freeze protocol, new target cohorts, old-telemetry-only running threshold and three-stage allocation ledger.
2. Implement causal exact-quota selector and six-condition driver atop the existing serving functions. Test quota conservation, stale fallback, no phase access, trace pairing, stage gates and budget guards.
3. Run local integration checks; freeze source/input hashes. Add CPU grading/decision inside each allocated job and a lightweight serial coordinator. Coordinator submits at most3 allocations, after predecessor terminal accounting, with <=21600 cumulative seconds; stops on any failure or invalid experiment.
4. Submit stage1 only through coordinator; inspect progress and archive job IDs. Download complete raw artifacts and reports as available. Do not publish or message external channels. Final report distinguishes discovery, standard confirmation and conditional boundary study.
