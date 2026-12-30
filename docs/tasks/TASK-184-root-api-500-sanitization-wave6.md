# TASK-184 — Root API 500 Error-Detail Sanitization Wave 6 (`crawler_logs`, `canonical`, `eeat`, `hreflang`, `indexnow`, `cannibalization`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:30Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/{crawler_logs,canonical,eeat,hreflang,indexnow,cannibalization}.py`: sanitized all 18 endpoints' 500 `HTTPException` details (`except HTTPException: raise`, internal `logger.error(..., exc_info=True)`, generic 500 details) while preserving 400 validation errors.
- `tests/test_api_routes_error_sanitization_wave6.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_routes_error_sanitization_wave6.py tests/test_api_crawler_logs.py tests/test_api_canonical.py tests/test_api_eeat.py tests/test_api_hreflang.py tests/test_api_indexnow.py tests/test_api_cannibalization.py -q` -> **EXIT 0**: `172 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
