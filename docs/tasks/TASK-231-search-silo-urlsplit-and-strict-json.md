# TASK-231 — Search Silo Final Unguarded `urlsplit` + Strict `allow_nan=False` Core Layer

- **Wave**: 19 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `search-silo/search_silo/app.py`
  - `search-silo/search_silo/api.py`
  - `search-silo/search_silo/store.py`
  - `search-silo/search_silo/export_brief.py`
  - `search-silo/search_silo/cli.py`
  - `search-silo/search_silo/jobs.py`
  - `search-silo/search_silo/selfcheck.py`
  - `search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py`

## Summary
- Guarded `urllib.parse.urlsplit(raw_path)` (+ control-char check) inside `try/except ValueError` in `search-silo/search_silo/app.py` (`do_GET()`), returning clean HTTP `400` JSON on malformed paths.
- Enforced `allow_nan=False` across all 30 `json.dump`/`json.dumps` calls in the 7 core Search Silo modules (`app`, `api`, `store`, `export_brief`, `cli`, `jobs`, `selfcheck`).
- Added 7-test AST + runtime gate (`search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py`) proving **strictly `0` unguarded `urlparse`/`urlsplit` across all 47 `search-silo/search_silo/**/*.py` modules**.

## Verification Evidence
- `Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; python -m pytest search-silo/tests/test_search_silo_urlsplit_and_strict_json_gate.py search-silo/tests/test_api_and_store_malformed_input_hardening.py search-silo/tests/test_app.py search-silo/tests/test_export_brief.py search-silo/tests/test_jobs_and_providers_malformed_input_hardening.py -q`
  - Exit `0`: **`52 passed in 6.11s`** (`0 failed`, `0 skipped`, `0 warnings`).
