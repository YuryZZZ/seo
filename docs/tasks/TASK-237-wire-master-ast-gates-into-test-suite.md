# TASK-237 — Wire Repo-Wide Master AST Gates into `scripts/run_local_test_suite.py`

- **Wave**: 20 (`neon-4`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/run_local_test_suite.py`
  - `tests/test_run_local_test_suite.py`
  - `tests/test_operator_docs_and_ps1_modes.py`

## Summary
- Added `repo_master_ast_gates` (`profiles=("fast", "full")`) to `scripts/run_local_test_suite.py` running `test_src_zero_unguarded_urlparse_gate.py`, `test_zero_deprecation_antipatterns_gate.py`, and `test_local_scripts_zero_utcnow_gate.py` (`--profile fast` now 7 steps; `--profile full` now 11 steps).
- Updated `tests/test_run_local_test_suite.py` and `tests/test_operator_docs_and_ps1_modes.py` to assert the new step and step counts.

## Verification Evidence
- `python -m pytest tests/test_run_local_test_suite.py tests/test_operator_docs_and_ps1_modes.py -q`
  - Exit `0`: **`18 passed in 11.22s`** (`0 failed`, `0 skipped`, `0 warnings`).
- Worker live proof: `python scripts/run_local_test_suite.py --profile fast --step repo_master_ast_gates --json` → Exit `0`, `39 passed in 29.57s`.
