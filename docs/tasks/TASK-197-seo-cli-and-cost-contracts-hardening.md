# TASK-197 — Root `seo_cli.py` & `src/full_scale_cost_contracts.py` Malformed-Input Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:43Z)
- **Owner:** `neon-4` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `seo_cli.py`: added `_validate_http_url()` (guards malformed IPv6, out-of-range ports, control/null bytes, non-http(s) schemes) in `run_audit()` & `run_sitemap()`, validated `max_pages`/`port`/`host`/`output`, hardened `_resolve_safe_output_path()` & `run_pseo()` against null bytes and case-insensitive extensions.
- `src/full_scale_cost_contracts.py`: added `_as_dict()`, `_as_dict_list()`, `_safe_nonneg_float()`; hardened `build_from_package()`, `build_from_package_file()`, `_load_yaml()`, `_write_json(allow_nan=False)`, `_build_cost_intelligence_model()`, and nested payload/sort helpers against corrupt JSON/YAML, non-dict payloads, `NaN`/`±Inf`/`bool`/overflow budgets, and `intent: None` sort crashes.
- `tests/test_seo_cli_and_cost_contracts_hardening.py` (new, 40 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_seo_cli_and_cost_contracts_hardening.py -q` -> **EXIT 0**: `40 passed`.
- Worker also verified combined with `test_root_cli_dashboard_and_security.py` + `test_local_preload_and_utc_cleanup.py` -> **EXIT 0**: `88 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
