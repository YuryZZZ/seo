# TASK-171 — Root API 500 Error-Detail Sanitization Wave 3 (`sitemap`, `redirects`, `local_seo`, `information_gain`, `image_optimizer`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:13Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/{sitemap,redirects,local_seo,information_gain,image_optimizer}.py`: sanitized all 20 endpoints' 500 `HTTPException` details (`except HTTPException: raise`, internal `logger.error(..., exc_info=True)`, generic 500 detail) while preserving 4xx validation errors.
- `tests/test_api_routes_error_sanitization_wave3.py` (new, 6 tests covering all 20 endpoints + static source guard).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_routes_error_sanitization_wave3.py tests/test_api_sitemap.py tests/test_api_redirects.py tests/test_api_local_seo.py tests/test_api_information_gain.py tests/test_api_image_optimizer.py -q` -> **EXIT 0**: `175 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
