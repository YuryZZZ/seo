# TASK-179 — Root API 500 Error-Detail Sanitization Wave 5 (`rep`, `dom_rendering`, `edge_prerender`, `inp_loaf`, `mobile`, `cdn`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:25Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/{rep,dom_rendering,edge_prerender,inp_loaf,mobile,cdn}.py`: sanitized all 23 endpoints' 500 `HTTPException` details (`except HTTPException: raise`, internal `logger.error(..., exc_info=True)`, generic 500 details) while preserving 400 validation errors.
- `tests/test_api_dom_rendering.py`: updated `test_route_catalog_server_error` to assert sanitized generic 500 detail with zero raw exception leakage.
- `tests/test_api_routes_error_sanitization_wave5.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_routes_error_sanitization_wave5.py tests/test_api_rep.py tests/test_api_dom_rendering.py tests/test_api_edge_prerender.py tests/test_api_inp_loaf.py tests/test_api_mobile_parity.py tests/test_api_cdn.py -q` -> **EXIT 0**: `221 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
