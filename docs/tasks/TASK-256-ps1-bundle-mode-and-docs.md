# TASK-256 — Wire `local_export_bundle.py` into `Start-LocalSEOStack.ps1 -Mode Bundle` + Operator Docs

- **Wave**: 24 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/Start-LocalSEOStack.ps1`
  - `README.md`
  - `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`
  - `tests/test_operator_docs_and_ps1_modes.py`

## Summary
- Added `'Bundle'` to `[ValidateSet(...)]` in `scripts/Start-LocalSEOStack.ps1` (8 modes total) with `-OutputDir`, `-Brief`, `-Article`, `-Audit`, `-VerifyBundle`, and `-IncludeDoctor` parameters delegating cleanly to `scripts/local_export_bundle.py`.
- Documented `-Mode Bundle` and `python scripts/local_export_bundle.py` in `README.md` and `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`.
- Extended `tests/test_operator_docs_and_ps1_modes.py` with live `pwsh -Mode Bundle ... -IncludeDoctor -Json` packaging + `-VerifyBundle` round-trip tests.

## Verification Evidence
- `python -m pytest tests/test_operator_docs_and_ps1_modes.py tests/test_local_export_bundle.py -q`
  - Exit `0`: **`26 passed in 8.96s`** (`0 failed`, `0 skipped`, `0 warnings`).
