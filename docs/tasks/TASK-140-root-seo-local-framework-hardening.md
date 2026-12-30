# TASK-140: Root SEO/GEO Framework Local Runnability, Dashboard, Profile & CLI Hardening

- **Status**: DONE (validated locally; zero GCP billing / paid API dependencies)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T09:09:00Z
- **Completed**: 2026-12-30T10:12:05Z
- **Skill**: orchestrator-loop (Neon-5 local orchestrator — Wave 1, Neon-3)

## Goal
Ensure the Root SEO/GEO Framework (`src/api/main.py`, `src/main.py`, `seo_cli.py`) starts cleanly and runs reliably locally on Windows without GCP billing, SQLAlchemy/PostgreSQL, `psutil`, or external paid API keys, while fixing reproduced runtime/security defects.

## Gaps Reproduced (Pre-fix Probe via `.\venv\Scripts\python.exe`)
1. `src/main.py` did not call `register_exception_handlers(app)` and its `global_exception_handler` executed `request.state.get("request_time", "")` on Starlette's `State` object, raising `AttributeError: 'State' object has no attribute 'get'` (HTTP 500 empty body on `GET /api/v1/agents/nonexistent`).
2. `GET /api/v1/profile` crashed with HTTP 500 (`ModuleNotFoundError: No module named 'psutil'`) on `src/main.py` and returned `404` on `src/api/main.py`, breaking `dashboard.html`'s `fetch('/api/v1/profile')`.
3. `GET /dashboard` and `GET /dashboard.html` returned `404` on both `src/api/main.py` and `src/main.py`.
4. `src/main.py` `GET /ready` returned `{"ready": false, "checks": {"database": "error"}}` locally when `DATABASE_URL` was unset (and tried to import uninstalled `sqlalchemy`).
5. `SecurityHeadersMiddleware` emitted strict `Content-Security-Policy: default-src 'self'` on `/docs`, `/redoc`, and `/dashboard`, blocking Swagger/Dashboard inline scripts and CDN assets.
6. `GET /api/v1/jobs?limit=-1&offset=-5` returned HTTP `200` instead of `422` (`LIMIT -1` disables limit in SQLite).
7. `seo_cli.py sitemap https://example.com` exited with code `1` (`Please specify a command. Use --help for options.`) because `sitemap` was registered in `parse_args()` but omitted in `main()`.

## Changes Made
1. `src/api/routes/health.py`: Added `get_runtime_profile()` (uses `psutil` when installed, stdlib fallback otherwise) and mounted shared `GET /api/v1/profile`.
2. `src/api/main.py`: Mounted `GET /dashboard` and `GET /dashboard.html` serving root `dashboard.html` (404 when absent) and added `"dashboard": "/dashboard"` to `GET /`.
3. `src/main.py`: Registered `register_exception_handlers(app)`; replaced `request.state.get(...)` with `getattr(request.state, "request_time", None)` + UTC ISO fallback; added local-mode fallback in `lifespan` and `GET /ready` when `DATABASE_URL` is unset; removed crashing `psutil`-only `/api/v1/profile` duplicate; mounted `/dashboard` and `/dashboard.html`.
4. `src/middleware_security.py`: Kept `Content-Security-Policy: default-src 'self'` on API/root routes while allowing Swagger/Dashboard scripts/styles on `/docs`, `/redoc`, `/dashboard`, and `/dashboard.html`.
5. `src/api/routes/jobs.py`: Added `Query(10, ge=1, le=200)` and `Query(0, ge=0)` bounds on `GET /api/v1/jobs`.
6. `seo_cli.py`: Implemented `run_sitemap(url, output)` via `src.sitemap_generator.SitemapGenerator` and wired `sitemap` in `main()`.
7. `tests/test_local_framework_hardening.py` (new, 283 lines, 11 regression tests).

## Verification (Observed)
- **Pre-fix vs Post-fix Probes:** verified `GET /dashboard` -> 200 (3699B), `GET /api/v1/profile` -> 200 (`psutil_available: false`), `GET /api/v1/jobs?limit=-1&offset=-5` -> 422, `GET /api/v1/agents/nonexistent` -> 404 (`ERR_NOT_FOUND`) on both apps, `src.main` `GET /ready` -> 200 (`ready: true, mode: local`), `seo_cli.py sitemap` -> rc=0 valid XML.
- **Targeted Pytest (`.\venv\Scripts\python.exe -m pytest tests/test_local_framework_hardening.py tests/test_api_health.py tests/test_api_agents.py tests/test_api_jobs.py tests/test_middleware_security.py tests/test_sitemap_generator.py -v`):** `34 passed, 6 warnings in 105.45s (0:01:45)`.
- **`git diff --check`:** exit `0`.
