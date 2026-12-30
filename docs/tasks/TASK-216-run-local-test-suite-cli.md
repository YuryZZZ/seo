# TASK-216 — Zero-GCP One-Command Local Test Suite Runner (`scripts/run_local_test_suite.py`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:22Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/run_local_test_suite.py` (new, stdlib-only CLI): supports `--profile fast|full`, `--json` (`allow_nan=False`), `--dry-run`, `--fail-fast`, `--step`, `--timeout`; auto-strips GCP/cloud/paid env vars (names-only logging) and unsets `PYTHONPATH` for `search_silo_full` bare-pytest.
  - `fast` profile (6 steps): `local_doctor`, `web_uis_zero_innerhtml`, `waterfall_contracts_validate`, `waterfall_contracts_tests`, `waterfall_studio_loopback_e2e`, `local_doctor_tests`.
  - `full` profile (10 steps): adds `local_bridge_e2e`, `local_stack_launcher`, `search_silo_full`, `root_core_and_security`.
- `tests/test_run_local_test_suite.py` (new, 9 tests).

## Observed Verification (Local PC Only)
- `python scripts/run_local_test_suite.py --dry-run --json` -> **EXIT 0** (`ok: true`, `zero_gcp: true`, `total_steps: 6`).
- `python -m pytest tests/test_run_local_test_suite.py -q` -> **EXIT 0**: `9 passed` (`0 warnings`).
- Worker also verified live `python scripts/run_local_test_suite.py --profile fast --json` -> **EXIT 0** (`6/6` steps passed).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
