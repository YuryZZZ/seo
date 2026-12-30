# TASK-199 — Root Core API Routes Malformed-Input Fuzzing & Global `RequestValidationError` Non-Finite Float Fix

- **Status:** DONE (local PC only, 2 real HTTP 500 root causes fixed, verified green 2026-12-30T15:51Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/exceptions.py`: added `_sanitize_json_value()` and registered a `RequestValidationError` handler inside `register_exception_handlers(app)` so `NaN`/`Infinity`/`-Infinity`, raw invalid-UTF8 `bytes`, and `Exception` objects in `exc.errors()` return clean RFC-8259 HTTP `422` instead of crashing FastAPI's `JSONResponse` with HTTP `500`.
- `src/api/routes/decay.py`: added `_ensure_finite_floats()` rejecting non-finite float fields (`custom_half_life_days`, `current_position`, `baseline_position`) with clean HTTP `422`.
- `tests/test_api_core_routes_malformed_input_fuzz.py` (new, 121 fuzz tests across `audit`, `validation`, `geo_optimizer`, `decay`, `local_preload`, and `src.main:app` parity).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_core_routes_malformed_input_fuzz.py tests/test_api_main_parity_and_error_sanitization.py -q` -> **EXIT 0**: `132 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
