# TASK-209 — Offline `scripts/validate_costs_contracts_outputs.py` Hardening & `--json` Mode

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:05Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/validate_costs_contracts_outputs.py`: added null-byte path rejection, strict non-finite JSON rejection (`NaN`/`Infinity`/`-Infinity`), corrupt JSON/YAML & container-type guards across all required/optional artifacts, and a machine-readable `--json` CLI flag (`ok`, `status`, `zero_gcp: true`, `check_results`, `allow_nan=False`).
- `tests/test_validate_costs_contracts_outputs.py` (new, 16 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_validate_costs_contracts_outputs.py tests/test_seo_cli_and_cost_contracts_hardening.py -q` -> **EXIT 0**: `56 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
