# TASK-260 — Wire `-Mode SiteAudit` & `-Mode ArticleGate` into `Start-LocalSEOStack.ps1` + Docs

- **Wave**: 25 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/Start-LocalSEOStack.ps1`
  - `README.md`
  - `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`
  - `tests/test_operator_docs_and_ps1_modes.py`

## Verification Evidence
- `python -m pytest tests/test_operator_docs_and_ps1_modes.py tests/test_local_run_offline_pipeline.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`43 passed in 34.47s`** (`0 failed`, `0 skipped`, `0 warnings`).
