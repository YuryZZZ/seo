# TASK-234 — Search Silo Remaining 9 Secondary Modules `allow_nan=False` Sweep -> 100% Strict JSON Across All 47 Modules

- **Wave**: 20 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `search-silo/search_silo/cloud_vault.py`
  - `search-silo/search_silo/fastapi_llm.py`
  - `search-silo/search_silo/http.py`
  - `search-silo/search_silo/keyprompt.py`
  - `search-silo/search_silo/langfuse_logger.py`
  - `search-silo/search_silo/langfuse_tracer.py`
  - `search-silo/search_silo/silo_mapper.py`
  - `search-silo/search_silo/vault.py`
  - `search-silo/search_silo/web_auth.py`
  - `search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py`
  - `search-silo/tests/test_http_endpoint_and_web_auth_hardening.py`
  - `search-silo/tests/test_final_modules_malformed_input_hardening.py`

## Summary
- Added `allow_nan=False` to all 12 remaining `json.dumps` calls across the 9 secondary Search Silo modules.
- Expanded `search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py` to enforce **100% `allow_nan=False` across all 47 `search-silo/search_silo/**/*.py` modules (`42/42` calls, zero exclusions)** alongside `0/47` unguarded `urlparse`/`urlsplit`.
- Aligned 2 hardening tests to assert both strict `ValueError` on `_sign`/`_sign_state` and defense-in-depth rejection on hand-crafted raw `NaN`/`Infinity` signed payloads.

## Verification Evidence
- `Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; python -m pytest search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py search-silo/tests/test_silo_mapper.py search-silo/tests/test_http_endpoint_and_web_auth_hardening.py search-silo/tests/test_final_modules_malformed_input_hardening.py -q`
  - Exit `0`: **`33 passed in 8.12s`** (`0 failed`, `0 skipped`, `0 warnings`; worker 9-suite check **`95 passed in 11.75s`**).
