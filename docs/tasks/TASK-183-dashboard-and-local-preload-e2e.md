# TASK-183 — Root `dashboard.html` & `local_preload` E2E Parity on `src/main.py` & `src/api/main.py` + IPv6 Guard

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:23Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/local_preload.py`: wrapped `urlparse(candidate)` in `_normalize_domain()` with `try/except ValueError` so malformed IPv6 `own_domain` inputs fall back cleanly instead of raising HTTP `500`.
- `tests/test_dashboard_and_local_preload_e2e.py` (new, 13 parametrized tests across both `src.main:app` and `src.api.main:app` with network blocked): covers `/dashboard`, `/dashboard.html`, `/api/v1/profile`, `/api/v1/local/costs-contracts/summary`, `/api/v1/local/preload/costs-contracts`, and `POST /api/v1/local/preload/costs-contracts/blueprint` (determinism, malformed IPv6 fallback, 422 validation, security headers, and exact JSON parity between both apps).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_dashboard_and_local_preload_e2e.py tests/test_local_preload_and_utc_cleanup.py -q` -> **EXIT 0**: `29 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
