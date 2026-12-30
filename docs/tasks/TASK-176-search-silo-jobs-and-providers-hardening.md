# TASK-176 — Search Silo `jobs.py` & `providers/{bing,serp_features,keyword_volume}.py` Malformed-Input Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:19Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `search-silo/search_silo/jobs.py`: guarded `_norm_domain()`, `validate_config()`, and `_keywords()` against malformed IPv6 URLs, non-strings, `bool`, `NaN`/`Inf`, and negative limits.
- `search-silo/search_silo/providers/bing.py`: hardened `_date()` overflow/OSError, `BingWebmaster` non-dict/non-list/non-finite metrics, and `IndexNow.submit()` URL validation.
- `search-silo/search_silo/providers/serp_features.py`: hardened `SerpApiFeatures` URL/domain/position parsing against malformed IPv6 URLs, non-dict/non-list payloads, and non-finite positions.
- `search-silo/search_silo/providers/keyword_volume.py`: hardened `_int_or_none`, `_float_or_none`, `_month` (`1..12`), and DataForSEO / Google Ads / KeywordsEverywhere normalizers against malformed payloads and non-finite volume/CPC values.
- `search-silo/tests/test_jobs_and_providers_malformed_input_hardening.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest search-silo/tests/test_jobs_and_providers_malformed_input_hardening.py search-silo/tests/test_jobs.py search-silo/tests/test_keyword_volume.py search-silo/tests/test_serp_features.py -q` -> **EXIT 0**: `87 passed`.
- Worker also verified `test_hydrogen_regressions`, `test_security`, `test_jobs_queue`, `test_keywords_everywhere`, `test_hydrogen_providers`, `test_hydrogen_providers_and_errors` -> **EXIT 0** (`164 passed` total).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
