# TASK-218 — Root `tests/test_api_decay.py` & `decay.py` Deprecation Warning Cleanup

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:17Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/decay.py`: replaced deprecated `status.HTTP_422_UNPROCESSABLE_ENTITY` with `status.HTTP_422_UNPROCESSABLE_CONTENT`.
- `tests/test_api_decay.py`: replaced all 6 deprecated `datetime.utcnow()` calls with `datetime.now(timezone.utc)`.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_decay.py -W error::DeprecationWarning -q` -> **EXIT 0**: `22 passed` (`0 warnings`).
- Worker also verified with `test_api_core_routes_malformed_input_fuzz.py` under `-W error::DeprecationWarning` -> **EXIT 0**: `143 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
