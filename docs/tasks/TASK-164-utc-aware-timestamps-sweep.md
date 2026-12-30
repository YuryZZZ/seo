# TASK-164 — Python 3.12 Timezone-Aware UTC Sweep (`decay.py`, `routes.py`, `repository.py` + Search Silo Audit)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:06Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- Audited `search-silo/search_silo/{models,store,jobs,app,export_brief,langfuse_tracer,silo_mapper}.py` -> confirmed `0` `datetime.utcnow()` calls (already using `models.utcnow()` / `datetime.now(timezone.utc)`).
- `src/api/routes/decay.py`: added `_days_since_iso()` normalizing naive, `Z`, `+00:00`, and offset-aware ISO-8601 strings to UTC-aware datetimes (eliminating naive-vs-aware `TypeError`), and switched `POST /api/v1/decay/refresh` to `datetime.now(timezone.utc).isoformat()`.
- `src/decay.py`: added `_parse_utc_iso()` and replaced 3 `datetime.utcnow()` calls with `datetime.now(timezone.utc)`.
- `src/api/routes.py` & `src/db/repository.py`: replaced 4 + 3 `datetime.utcnow()` calls with `datetime.now(timezone.utc)`.
- `tests/test_utc_aware_timestamps_sweep.py` (new, 14 tests): AST zero-`.utcnow` guard across all 11 modules + timezone-aware ISO tests for `decay.py` and `src/decay.py`.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_utc_aware_timestamps_sweep.py tests/test_local_preload_and_utc_cleanup.py -W error::DeprecationWarning -q` -> **EXIT 0**: `30 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
