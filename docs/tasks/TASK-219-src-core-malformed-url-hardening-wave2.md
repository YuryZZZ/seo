# TASK-219 — Root `src/` Non-API Malformed-URL Hardening Wave 2 (6 Core Modules)

- **Wave**: 17 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/apis/google_analytics.py`
  - `src/backlinks/analyzer.py`
  - `src/competitor_analyzer.py`
  - `src/log_analyzer.py`
  - `src/orchestrator.py`
  - `src/research_service.py`
  - `tests/test_src_core_malformed_url_hardening_wave2.py`

## Summary
- Hardened 6 non-API `src/` modules (`google_analytics`, `backlinks/analyzer`, `competitor_analyzer`, `log_analyzer`, `orchestrator`, `research_service`) against non-strings, blank/control chars (`<32`/`127`), malformed IPv6, and invalid/out-of-range ports via `.port` validation.
- Combined with `TASK-220` (`0bc5d8c`), brings ALL tracked non-optional `src/` modules to **`0`** unguarded `urlparse()`/`urlsplit()` calls.
- Added 58 new tests + AST structural guard in `tests/test_src_core_malformed_url_hardening_wave2.py`.

## Verification Evidence
- `python -m pytest tests/test_src_core_malformed_url_hardening_wave2.py tests/test_crawl_budget.py tests/test_orchestrator_keyword_phase.py tests/test_utc_aware_timestamps_sweep_wave4.py -q`
  - Exit `0`: **`82 passed in 15.46s`** (`0 failed`, `0 skipped`, `0 warnings`).
