# TASK-160 — Root API `src/api/main.py` Middleware Parity & Route 500 Error-Detail Sanitization

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:02Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/main.py`: mounted `SecurityHeadersMiddleware` and `RateLimitingMiddleware(max_requests=100, window_seconds=60)` for parity with `src/main.py`, plus sanitized `@app.exception_handler(Exception)` `global_exception_handler` (logs internally with `exc_info=True`, returns generic `"Internal server error"` + `timestamp`).
- `src/api/routes/{pseo,audit,validation,geo_optimizer,decay}.py`: sanitized 500 `HTTPException` details to prevent raw `str(e)`/`str(exc)` leakage while preserving internal server-side logging (`exc_info=True`) and 4xx validation errors.
- `tests/test_api_validation.py`: updated 3 internal-error route tests to assert sanitized 500 details with zero raw exception leakage.
- `tests/test_api_main_parity_and_error_sanitization.py` (new, 11 tests): covers middleware registration, headers, dashboard CSP, 429 rate limiting, global 500 sanitization, and route-level 500 sanitization across all 5 route modules.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_main_parity_and_error_sanitization.py tests/test_root_cli_dashboard_and_security.py tests/test_middleware_security.py tests/test_api_validation.py -q` -> **EXIT 0**: `68 passed`.
- Worker also verified `test_api_validation`, `test_api_audit_engine`, `test_api_geo_optimizer`, `test_api_decay` -> **EXIT 0**: `106 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
