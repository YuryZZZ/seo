# TASK-276 — Wire `-Mode Interview` & `-Mode Pipeline` into `Start-LocalSEOStack.ps1` + Docs

- **Sprint**: Product Sprint 3 (`neon-2`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/Start-LocalSEOStack.ps1`
  - `README.md`
  - `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`
  - `tests/test_operator_docs_and_ps1_modes.py`

## Verification Evidence
- `Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_studio_ui.py tests/test_all_local_web_uis_zero_innerhtml_gate.py search-silo/tests/test_studio_waterfall_handoff_and_xss.py tests/test_operator_docs_and_ps1_modes.py -q`
  - Exit `0`: **`46 passed in 24.20s`** (`0 failed`, `0 skipped`, `0 warnings`).
