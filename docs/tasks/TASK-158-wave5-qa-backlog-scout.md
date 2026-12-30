# TASK-158 — Wave 5 QA & Local-Only Backlog Scout

- **Status:** DONE (read-only backlog produced; 2026-12-30T14:54Z)
- **Owner:** `neon-5`
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Prioritized Wave 5 Disjoint Local-Only Backlog
1. **[P1 | TASK-159]** Search Silo `report_html.py`, `ai_visibility.py`, `competitors.py`, `silo_mapper.py` malformed-input hardening + `search-silo/tests/test_report_html_and_ai_visibility_hardening.py`.
2. **[P1 | TASK-160]** Root API `src/api/main.py` middleware parity (`SecurityHeadersMiddleware` + `RateLimitingMiddleware`) & route 500 error-detail sanitization (`src/api/routes/{pseo,audit,validation,geo_optimizer,decay}.py`) + `tests/test_api_main_parity_and_error_sanitization.py`.
3. **[P1 | TASK-161]** Fix `search-silo/tests/` bare-pytest silent-skip footgun (`search-silo/tests/conftest.py` + narrow `ImportError` guards in `test_local_api_cors_auth_and_volumes.py`, `test_hydrogen_regressions.py`, `test_security.py`).
4. **[P2 | TASK-162]** Waterfall Contracts `L2-901`/`L2-904` W1 offline-nullability alignment, `CONTRACT_REPORT.md` refresh & un-skip real-spec test in `test_validate_contracts.py`.
5. **[P2 | TASK-163]** Expose deterministic `site_discovery` (TASK-149) via Waterfall local/HTTP endpoint (`POST /v2/site-discovery`) + `test_site_discovery_endpoint.py`.
6. **[P2 | TASK-164]** Python 3.12 timezone-aware UTC sweep (`search-silo/search_silo/` + `src/api/routes/decay.py`, `src/api/routes.py`, `src/db/repository.py`) + `tests/test_utc_aware_timestamps_sweep.py`.
7. **[P3 | TASK-165]** Docs link portability (`docs/CURRENT_STATUS.md` stale path & `file:///` links) & pytest config deduplication (`pyproject.toml` vs `pytest.ini`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
