# TASK-154 — Search Silo `competitors.py`, `report_html.py` & `providers/bing.py` Malformed-Row, Non-Finite & URL Hardening

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** Wave 4 `Wave4-Neon-1` (Orchestrator verified)

## Summary of Changes

1. **`search-silo/search_silo/competitors.py` (`+25/-` lines)**
   - Hardened `_latest_audit()` to catch malformed JSON, non-dict payloads, and invalid row types, returning `None` cleanly instead of raising `JSONDecodeError`/`AttributeError`.
   - Hardened `leaderboard()` to ignore zero, negative, `bool`, non-finite, non-numeric, and overflow positions before computing `1.0 / pos` visibility scores.
   - Hardened `keyword_gaps()` to filter SERP rows to valid positive finite positions, coerce non-finite/non-numeric/bool metrics safely before `statistics.median()`, and strictly require `list` of `str` for `schema_types` via `_safe_str_list()`.
2. **`search-silo/search_silo/report_html.py` (`+20/-` lines)**
   - Hardened `_num`, `_dec1`, `_vis`, and `_share` against `NaN`/`Infinity`/`bool`/unparseable strings, rendering `&mdash;` cleanly without crashing `/report.html`.
   - Scoped `_latest_engines_by_keyword()` to `site_domain=store.scope_domain()` to prevent cross-site engine leakage in multi-tenant databases.
3. **`search-silo/search_silo/providers/bing.py` (`+26/-` lines)**
   - Hardened `_date()` with `OSError`/`OverflowError`/`ValueError` guards for extreme `/Date(...)` millisecond timestamps on Windows.
   - Hardened `_rows()` / `rank_and_traffic()` numeric coercion against `None`, non-numeric, and non-finite metric values.
   - Hardened `IndexNow.submit()` to reject non-`http`/`https` schemes and hostless URLs (`netloc == ""`) with `ValueError`.
4. **Regression Tests (`search-silo/tests/test_competitors_report_bing_hardening.py`, new)**
   - Offline regression suite covering malformed `data_json`, `position == 0`/`NaN`/`bool`, string `schema_types`, non-finite report formatters, multi-tenant engine scoping, extreme Bing timestamps/`None` metrics, and `IndexNow.submit()` invalid URL rejection.

## Verification Evidence

- Orchestrator pytest: `$env:PYTHONPATH="search-silo"; .\venv\Scripts\python.exe -m pytest search-silo/tests/test_competitors_report_bing_hardening.py search-silo/tests/test_report_html.py search-silo/tests/test_report_html_and_ai_visibility_hardening.py search-silo/tests/test_api.py -q` -> exit `0`, **`40 passed, 1 warning in 15.03s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
