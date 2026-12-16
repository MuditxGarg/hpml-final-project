# Pressure-qualified rerun

1. Add tested background-only pressure/recovery and deadline criteria, with frozen rate ladder and two confirmation seeds.
2. Add opt-in qualification to the existing driver; preserve old mode and raw artifact format. New Slurm entry uses the same cached environment and GPU cap.
3. Validate pure criteria and driver integration. Freeze bundle and source hashes. Submit only after fresh single-GPU authorization; record the one job ID.
4. Retrieve all qualification attempts and, if qualification passes, matched policy results. Grade and report whether evaluation controls retained pressure. No automatic replacement.
