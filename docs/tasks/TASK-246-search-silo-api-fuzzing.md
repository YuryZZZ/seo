# TASK-246 — Search Silo FastAPI Endpoints Malformed-Input & Fuzzing Suite

- **Wave**: 22 (`neon-4`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `search-silo/search_silo/api.py`
  - `search-silo/tests/test_search_silo_api_fuzzing.py`

## Summary
- Caught & fixed a real non-finite float defect in `search-silo/search_silo/api.py`: `POST /silo/chat` accepted nested `NaN`/`Infinity` inside `silo_context` and forwarded them downstream. Added recursive `_ensure_finite_json_value()` rejecting non-finite floats with HTTP `422`.
- Added 203 offline fuzz tests (`search-silo/tests/test_search_silo_api_fuzzing.py`) with isolated `tmp_path` SQLite DB, blocked external network, canary token redaction checks, and strict RFC-8259 JSON assertions (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; python -m pytest search-silo/tests/test_search_silo_api_fuzzing.py search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py -q`
  - Exit `0`: **`210 passed in 66.44s`** (`0 failed`, `0 skipped`, `0 warnings`).
