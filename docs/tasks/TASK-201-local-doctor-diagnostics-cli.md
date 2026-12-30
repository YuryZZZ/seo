# TASK-201 — Zero-GCP Local PC Operator Diagnostics CLI (`scripts/local_doctor.py`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:46Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/local_doctor.py` (new, stdlib-only CLI with `--json`, `--ports`, loopback-only `--host`, `--repo-root`): checks Python runtime/venv, 7 core packages, loopback ports (`8000`, `8081`, `8082`), SQLite temp create/read/write/cleanup, `pytest.ini` single-source config, 6 key local entrypoints, and names-only zero-GCP shell hygiene.
- `tests/test_local_doctor.py` (new, 5 tests).

## Observed Verification (Local PC Only)
- `python scripts/local_doctor.py` -> **EXIT 0**: `OVERALL: HEALTHY (zero_gcp=True)`.
- `python -m pytest tests/test_local_doctor.py -q` -> **EXIT 0**: `5 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
