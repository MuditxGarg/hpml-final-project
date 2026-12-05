# Deviations and clarifications for #11

- **2026-11-28, before any #11 cell was scored (clarification, not a change):** PROTOCOL.md does not say what happens if two fixed actions tie for the best primary metric on a schedule. Rule: `kv-ladder` must beat every tied action, each with a paired 95% interval above zero. This is the stricter reading. `decide.py` implements it.
