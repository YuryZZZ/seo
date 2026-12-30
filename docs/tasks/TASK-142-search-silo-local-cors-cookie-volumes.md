# TASK-142 — Search Silo Local CORS, OAuth Cookie Hardening, Blank Volumes Guard & Studio Fallback

- **Status:** COMPLETED & VERIFIED (Local-First Wave 2)
- **Date:** 2026-12-30
- **Owner:** Wave 2 Neon-1 (Search Silo Local Integration Engineer), approved & merged by Orchestrator

## Summary of Changes

1. **Localhost-only CORS middleware (`search-silo/search_silo/api.py`)**
   - Added `LOCALHOST_CORS_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"` and `_configure_cors(app)` using FastAPI `CORSMiddleware` with explicit methods (`GET, POST, PUT, PATCH, DELETE, OPTIONS`) and headers (`Authorization, X-Silo-Token, Content-Type, Accept`).
   - Outside production (`K_SERVICE`, `CLOUD_RUN_JOB`, `SEARCH_SILO_ENV=production`), loopback origins are allowed for local multi-app studio integration while external origins are rejected.
   - In production, wildcard origins are rejected and CORS is only enabled when explicit non-wildcard `SEARCH_SILO_CORS_ORIGINS` are configured.
2. **Local HTTP OAuth cookie compatibility (`search-silo/search_silo/api.py`)**
   - Updated `auth_google_callback()` to set `secure=_cookie_secure(request)` instead of hardcoding `secure=True`, matching the session-login helper so localhost HTTP sign-in works while HTTPS/production keeps `Secure=True`.
3. **Blank keywords validation on `POST /volumes` (`search-silo/search_silo/api.py`)**
   - Normalized `req.keywords` via `_clean_keywords()` when explicitly supplied and returned HTTP `422` (`keywords are required`) when the cleaned list is empty.
4. **Studio fallback domain (`search-silo/search_silo/web/studio.html`)**
   - Replaced hardcoded `"costs-and-contracts.co.uk"` fallback in `window.generatePageForNode` with `PRESET_SITE.domain`.
5. **Regression tests (`search-silo/tests/test_local_api_cors_auth_and_volumes.py`)**
   - Added unit/API tests covering localhost vs external CORS preflight, production wildcard rejection, `auth_google_callback` cookie `Secure` flag across HTTP/HTTPS/production, `POST /volumes` empty/blank keyword 422 validation, and `studio.html` preset domain fallback.

## Verification Evidence

- Command: `python -m unittest test_local_api_cors_auth_and_volumes test_hydrogen_api_routes test_studio_preload_and_developments test_hydrogen_studio_ui` (with `PYTHONPATH=search-silo;search-silo/tests`)
- Observed result: `Ran 69 tests in 243.857s — OK`
- Zero GCP or paid API calls; zero unrelated files staged.
