# TASK-173 — Search Silo `api.py`, `store.py`, `export_brief.py` Malformed-Input Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:14Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `search-silo/search_silo/api.py`: hardened `_safe_int()`, `checked_domain()`, `_verify_oauth_browser_state()`, `_validate_bing_broker_payload()`, and `_handle_broker_receive()` against `NaN`/`±Inf`/`bool`/overflow/non-ASCII/corrupt base64/malformed JSON.
- `search-silo/search_silo/store.py`: added `_safe_nonneg_int()`, `_safe_finite_float()`, `_safe_domain()`, `_safe_json_dict()`; hardened budget/cost helpers, `save_serp()`/`save_ai_answer()`, and SQLite JSON readers (`latest_silo_map`, `list_content_briefs`, `list_generated_pages`).
- `search-silo/search_silo/export_brief.py`: added `_safe_domain_of()` and `_safe_finite_num()`; hardened `_site_domain()`, `_page_key()`, and `owned_metrics`/`ai_citations` aggregation (strict `allow_nan=False` safe).
- `search-silo/tests/test_api_and_store_malformed_input_hardening.py` (new, 9 tests).

## Observed Verification (Local PC Only)
- `python -m pytest search-silo/tests/test_api_and_store_malformed_input_hardening.py search-silo/tests/test_local_api_cors_auth_and_volumes.py -q` -> **EXIT 0**: `24 passed`.
- Worker also verified `test_export_brief`, `test_api`, `test_url_global_and_extras_malformed`, `test_hydrogen_api_routes` -> **EXIT 0**: `60 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
