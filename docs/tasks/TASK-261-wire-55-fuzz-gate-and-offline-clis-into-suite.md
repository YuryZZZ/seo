# TASK-261 — Wire 55/55 Fuzz Gate & Offline Product CLI/E2E Suites into `scripts/run_local_test_suite.py`

- **Wave**: 25 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/run_local_test_suite.py`
  - `tests/test_run_local_test_suite.py`

## Summary
- Added `tests/test_all_55_api_routes_fuzz_coverage_gate.py` to `repo_master_ast_gates` (5 repo-wide gates) and added `offline_product_clis_and_e2e` (`profiles=("fast", "full")`) covering `test_local_export_bundle.py`, `test_local_site_audit_cli.py`, `test_local_article_gate_cli.py`, and `test_local_offline_full_pipeline_e2e.py` (`fast=8` steps, `full=12` steps).
- Updated `tests/test_run_local_test_suite.py` assertions for the new step counts and commands.

## Verification Evidence
- `python -m pytest tests/test_run_local_test_suite.py -q`
  - Exit `0`: **`9 passed in 3.69s`** (`0 failed`, `0 skipped`, `0 warnings`).
- Worker live proof: `--step offline_product_clis_and_e2e` → **`51 passed in 41.93s`**; `--step repo_master_ast_gates` → **`46 passed in 34.61s`**.
