# TASK-161 — Fix `search-silo/tests/` Bare-Pytest Silent-Skip Footgun (`conftest.py` + Narrow `ImportError` Guards)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:00Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `search-silo/tests/conftest.py` (new): inserts resolved `search-silo` root onto `sys.path` so bare `python -m pytest search-silo/tests/...` from repo root works without `PYTHONPATH=search-silo`.
- `search-silo/tests/test_local_api_cors_auth_and_volumes.py`, `search-silo/tests/test_hydrogen_regressions.py`, `search-silo/tests/test_security.py`: narrowed optional-dependency `except ImportError` guards to `fastapi`/`httpx`/`starlette` only so broken `search_silo` imports fail loudly instead of silently skipping.
- `search-silo/tests/test_security.py`: aligned `test_sitemap_on_another_host_is_never_fetched` with Wave 3 TASK-153 (`2efef3f`, `site_audit.py` early unsafe-URL rejection for metadata IP `169.254.169.254`).

## Observed Verification (Local PC Only)
- `Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; python -m pytest search-silo/tests/test_local_api_cors_auth_and_volumes.py search-silo/tests/test_hydrogen_regressions.py search-silo/tests/test_security.py -q` -> **EXIT 0**: `56 passed` (`0 failed`, `0 skipped`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
