# TASK-221 — Wire `-Mode TestFast` & `-Mode TestFull` into `Start-LocalSEOStack.ps1` and README

- **Wave**: 17 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/Start-LocalSEOStack.ps1`
  - `README.md`
  - `tests/test_operator_docs_and_ps1_modes.py`

## Summary
- Added `TestFast` and `TestFull` to `[ValidateSet(...)]` in `scripts/Start-LocalSEOStack.ps1` alongside `[switch]$DryRun`, delegating cleanly to `scripts/run_local_test_suite.py --profile fast|full` (passing `--dry-run` and `--json` when requested).
- Updated `README.md` Windows PowerShell Unified Launcher table and Cross-Platform Python Operator CLIs section with `TestFast`, `TestFull`, and `python scripts/run_local_test_suite.py --profile fast|full --json`.
- Extended `tests/test_operator_docs_and_ps1_modes.py` with live `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFast|TestFull -DryRun -Json` assertions and README documentation checks.

## Verification Evidence
- `python -m pytest tests/test_operator_docs_and_ps1_modes.py tests/test_run_local_test_suite.py -q`
  - Exit `0`: **`18 passed in 11.48s`** (`0 failed`, `0 skipped`, `0 warnings`).
