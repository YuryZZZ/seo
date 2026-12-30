# TASK-159 — Search Silo `report_html`, `ai_visibility`, `competitors`, `silo_mapper` Malformed-Input Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:02Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `search-silo/search_silo/report_html.py`: added `_finite_float()` and `_safe_domain_of()`; hardened `_num`, `_dec1`, `_vis`, `_share` against `None`, `bool`, `NaN`, `±Inf`, `OverflowError`, and non-numeric strings (rendering `&mdash;`).
- `search-silo/search_silo/ai_visibility.py`: added `_safe_urlparse()` and `_safe_domain_of()`; hardened `_root()`, `check_llms_txt()`, `ai_crawler_access()`, `ai_readiness()`, and citation helpers against malformed/invalid IPv6 URLs and invalid ports.
- `search-silo/search_silo/competitors.py`: added `_safe_float()`, `_safe_metric()`, `_safe_str_list()`, `_safe_domain_of()`; hardened `_latest_audit()`, `leaderboard()` (zero-division safe), `keyword_gaps()`, `full_report()`, and `fetch_backlinks()`.
- `search-silo/search_silo/silo_mapper.py`: added `_safe_urlsplit()` and `_safe_domain_of()`; hardened `trigger_langflow()`, `build_silo_map()`, and `_enrich_keyword_live()`.
- `search-silo/tests/test_report_html_and_ai_visibility_hardening.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest search-silo/tests/test_report_html_and_ai_visibility_hardening.py search-silo/tests/test_geo_2027_and_site_audit_hardening.py -q` -> **EXIT 0**: `22 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
