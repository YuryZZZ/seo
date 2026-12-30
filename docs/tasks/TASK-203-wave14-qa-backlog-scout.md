# TASK-203 — Wave 14 QA & Local-Feature Backlog Scout

- **Status:** DONE (read-only backlog produced; 2026-12-30T15:46Z)
- **Owner:** `neon-5`
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Prioritized Wave 14 Disjoint Local-Only Backlog
1. **[P1 | TASK-204]** Root `dashboard.html` interactive Blueprint Builder (`POST /api/v1/local/preload/costs-contracts/blueprint`) & runtime profile card (`innerHTML=0`, `node --check`) + `tests/test_dashboard_blueprint_ui.py`.
2. **[P1 | TASK-205]** Root URL-heavy core engines malformed-URL hardening (`src/api/{redirect,canonical,sitemap,hreflang,indexnow}_engine.py` — 13 unguarded `urlparse`/`urlsplit` sites) + `tests/test_api_engines_malformed_url_hardening.py`.
3. **[P1 | TASK-206]** Search Silo `studio.html` cross-app Waterfall Studio (`8082`) handoff, `/brief` export action & XSS-safe DOM cleanup (eliminating 11 legacy `innerHTML` sites) + `search-silo/tests/test_studio_waterfall_handoff_and_xss.py`.
4. **[P2 | TASK-207]** Waterfall Studio UI (`local_studio_ui.py`) legacy `innerHTML` elimination Wave 1 + `test_local_studio_ui.py`.
5. **[P2 | TASK-208]** Unified local operator docs (`README.md`, `LOCAL_PC_QUICKSTART.md`, `search-silo/README.md`) & `Start-LocalSEOStack.ps1 -Mode Doctor` wiring to `scripts/local_doctor.py` + `tests/test_operator_docs_and_ps1_modes.py`.
6. **[P2 | TASK-209]** Offline `scripts/validate_costs_contracts_outputs.py` hardening (`--json` mode + corrupt/non-finite JSON guards) + `tests/test_validate_costs_contracts_outputs.py`.
7. **[P3 | TASK-210]** Waterfall Contracts `apply_contracts_to_spec.py` & `make_case.py` malformed-input hardening + `waterfall-contracts/tests/test_apply_and_make_case_hardening.py`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
