# TASK-153 — Search Silo `geo_2027.py` & `site_audit.py` Malformed-Input Hardening

- **Status:** COMPLETED & VERIFIED (Local-First Wave 3)
- **Date:** 2026-12-30
- **Owner:** Wave 3 `neon-5` (completed by Orchestrator during quota idle)

## Summary of Changes

1. **`search-silo/search_silo/geo_2027.py` (178 lines changed)**
   - Added defensive helpers: `_finite_number`, `_parse_json_dict`, `_safe_domain_of`, `_safe_latest_audit`, `_safe_str_list`, `_heading_tokens`.
   - Hardened `cwv_status` and `geo_2027_brief` against malformed JSON (`field_p75_json`), non-finite metrics (`NaN`, `Infinity`, `-Infinity`), booleans passed as numbers, and integer overflow (`10**400`), returning safe defaults instead of raising.
2. **`search-silo/search_silo/site_audit.py` (205 lines changed)**
   - Added `_is_public_ip`, `_is_valid_public_host`, `_parse_valid_http_url`, `_finite_num`.
   - Hardened sitemap `<loc>` parsing, robots.txt, and sitemap index XML parsing against malformed/unsafe URLs and hosts; rejects disallowed host suffixes (`.localhost`, `.local`, `.internal`) and non-public IP targets.
3. **Regression Tests (`search-silo/tests/test_geo_2027_and_site_audit_hardening.py`, new, 524 lines, 10 unittest methods)**
   - Sets `SEARCH_SILO_ENV_FILE=os.devnull` for fully offline execution.
   - Covers malformed `field_p75_json`, `NaN`/`Inf`/`bool`/overflow metrics, unsafe sitemap `<loc>` entries, non-public hosts, and robots/sitemap-index XML edge cases.

## Verification Evidence

- Command: `$env:PYTHONPATH="search-silo"; python -m pytest search-silo/tests/test_geo_2027_and_site_audit_hardening.py -q` -> exit `0`, **`10 passed in 1.08s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
