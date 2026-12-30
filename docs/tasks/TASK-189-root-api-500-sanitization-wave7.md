# TASK-189 — Root API 500 Error-Detail Sanitization Wave 7 (`cwv_rum`, `outlines`, `sitemaps`, `cwv`, `geo`, `content_gap`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:35Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/{cwv_rum,outlines,sitemaps,cwv,geo,content_gap}.py`: sanitized all 18 endpoints' 500 `HTTPException` details (`except HTTPException: raise`, internal `logger.error(..., exc_info=True)`, generic 500 details) while preserving 400 validation errors.
- `tests/test_api_geo.py`: updated 2 500 tests to assert sanitized generic details with zero raw exception leakage.
- `tests/test_api_routes_error_sanitization_wave7.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_routes_error_sanitization_wave7.py tests/test_api_outlines.py tests/test_api_sitemaps.py tests/test_api_cwv.py tests/test_api_geo.py tests/test_api_content_gap.py -q` -> **EXIT 0**: `91 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
