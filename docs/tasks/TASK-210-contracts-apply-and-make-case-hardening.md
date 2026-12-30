# TASK-210 — Waterfall Contracts `apply_contracts_to_spec.py` & `make_case.py` Malformed-Input Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:06Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `waterfall-contracts/scripts/apply_contracts_to_spec.py`: rejected non-finite JSON constants (`NaN`/`Infinity`/`-Infinity`), added blank/null-byte/directory path validation, guarded `load_contracts()` & `apply()` against non-dict/non-list structures, and enforced `allow_nan=False` output serialization.
- `waterfall-contracts/scripts/make_case.py`: rejected non-finite JSON constants & `RecursionError`, added blank/null-byte/directory path validation, hardened `brief_errors()`, `find_brief()`, `inspect_case()`, `run_check()`, and enforced `allow_nan=False` in `run_build()`.
- `waterfall-contracts/tests/test_apply_and_make_case_hardening.py` (new, 8 unittest tests).

## Observed Verification (Local PC Only)
- `Push-Location waterfall-contracts; python -m unittest discover -s tests; Pop-Location` -> **EXIT 0**: `Ran 216 tests — OK` (`0 skipped`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
