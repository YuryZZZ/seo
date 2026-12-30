# TASK-140: Harden Root SEO/GEO Framework FastAPI Entrypoints, Local Dashboard, Profile Fallback & CLI Sitemap

- **Status**: DONE (validated locally; local-first mode — no GCP deployment executed)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T09:09:00Z
- **Completed**: 2026-12-30T10:12:05Z
- **Skill**: orchestrator-loop (Neon-5 Wave 1 — Neon-3)

## Goal
Ensure both Root SEO/GEO Framework FastAPI entrypoints (`src/api/main.py` and `src/main.py`) and `seo_cli.py` start and run cleanly on a local PC without GCP billing, external PostgreSQL/`sqlalchemy`, `psutil`, or paid API keys, while closing unhandled 500s and missing pagination bounds.

## Gaps Found & Reproduced (Pre-fix Probe)
1. `src/main.py` did not call `register_exception_handlers(app)` and its `global_exception_handler` called `request.state.get("request_time", "")` on Starlette's `State` object → `AttributeError: 'State' object has no attribute 'get'` (HTTP 500 empty body on `GET /api/v1/agents/nonexistent`).
2. `GET /api/v1/profile` crashed with HTTP 500 (`ModuleNotFoundError: No module named 'psutil'`) on `src/main.py` and returned `404` on `src/api/main.py`.
3. `dashboard.html` was unmounted (`404`) on both `src/api/main.py` and `src/main.py`.
4. `src/main.py` `GET /ready` returned `ready: false` locally when `DATABASE_URL` / `sqlalchemy` were absent.
5. `SecurityHeadersMiddleware` sent `Content-Security-Policy: default-src 'self'` on `/docs`, `/redoc`, and `/dashboard`, breaking Swagger UI and the local dashboard.
6. `GET /api/v1/jobs?limit=-1&offset=-5` returned HTTP `200` instead of `422`.
7. `seo_cli.py sitemap <url>` was registered in `parse_args()` but unhandled in `main()` (exit code `1`).

## Changes Made
- `src/api/routes/health.py`: added `get_runtime_profile()` with zero-dependency stdlib fallback when `psutil` is absent and mounted shared `GET /api/v1/profile`.
- `src/api/main.py`: mounted `GET /dashboard` and `GET /dashboard.html` serving `dashboard.html` (clean `404` if missing) and advertised `"dashboard": "/dashboard"` on `GET /`.
- `src/main.py`: registered `register_exception_handlers(app)`, fixed `global_exception_handler` (`getattr(request.state, "request_time", None)` with UTC ISO fallback), added local fallback in `lifespan` and `GET /ready` when `DATABASE_URL` is unset, removed duplicate `psutil`-only `/api/v1/profile`, and mounted `/dashboard` & `/dashboard.html`.
- `src/middleware_security.py`: preserved strict `default-src 'self'` CSP on API/root routes while relaxing CSP for `/docs`, `/redoc`, `/dashboard`, and `/dashboard.html`.
- `src/api/routes/jobs.py`: bounded `limit: int = Query(10, ge=1, le=200)` and `offset: int = Query(0, ge=0)` on `GET /api/v1/jobs`.
- `seo_cli.py`: implemented `run_sitemap(url, output)` using `src.sitemap_generator.SitemapGenerator` and wired `sitemap` in `main()`.
- `tests/test_local_framework_hardening.py` (new, 283 lines, 11 regression tests).

## Verification (Observed)
- Post-fix in-process probe (`src.api.main:app`, `src.main:app`, `seo_cli.py`):
  - `GET /`, `/health`, `/ready`, `/docs`, `/dashboard`, `/dashboard.html`, `/api/v1/profile` → `200` on both apps; `GET /ready` on `src/main.py` returns `{"ready":true,"mode":"local","checks":{"database":"local_fallback","job_store":"ok"}}`.
  - `GET /api/v1/jobs?limit=-1&offset=-5` → `422`.
  - `GET /api/v1/agents/nonexistent` → `404` (`ERR_NOT_FOUND`) on both apps.
  - `seo_cli.py sitemap https://example.com` → exit `0`, valid XML sitemap.
- Targeted pytest (`.\venv\Scripts\python.exe -m pytest tests/test_local_framework_hardening.py tests/test_api_health.py tests/test_api_agents.py tests/test_api_jobs.py tests/test_middleware_security.py tests/test_sitemap_generator.py -v`): **34 passed, 6 warnings in 105.45s (0:01:45)** (`EXIT=0`).
- Diff stat: `6 files changed, 176 insertions(+), 55 deletions(-)` + new `tests/test_local_framework_hardening.py`.

## Done Criteria
- [x] Both FastAPI entrypoints and `seo_cli.py` run cleanly locally with zero GCP/cloud/psutil/sqlalchemy requirements.
- [x] `/dashboard`, `/api/v1/profile`, `/ready`, exception handling, CSP, pagination bounds, and `seo_cli.py sitemap` verified.
- [x] All 34 targeted regression tests pass.
- [x] Scoped files committed locally on `master` (no push).
