# TASK-145 — Root SEO CLI Loopback/pSEO Security, CORS Hardening, Costs & Contracts Local Summary & Gate 2 Schema Extraction

- **Status:** COMPLETED & VERIFIED (Local-First Wave 2)
- **Date:** 2026-12-30
- **Owner:** Wave 2 Neon-4 (Root SEO Security & Dashboard Engineer), approved & merged by Orchestrator

## Summary of Changes

1. **CLI loopback default & pSEO output hardening (`seo_cli.py`)**
   - Defaulted `seo_cli.py serve --host` to `127.0.0.1` (`run_serve(port, host="127.0.0.1")`).
   - Added `_sanitize_filename_stem()` and `_resolve_safe_output_path()` rejecting `/`, `\`, `.`, `..`, and any path resolving outside `out_dir`.
   - Escaped rendered `title`, `meta_description`, `h1`, and `body` lines with `html.escape()` in `run_pseo()`.
2. **CORS configuration hardening (`src/api/config.py`, `src/api/main.py`, `src/main.py`)**
   - Replaced wildcard defaults with explicit localhost origins (`DEFAULT_CORS_ORIGINS` covering `127.0.0.1`/`localhost` on ports `8080`, `8081`, `8082`, `8088`).
   - Added `cors_allow_credentials` guard returning `False` whenever `"*"` is configured in `cors_origins`; wired both `src/api/main.py` and `src/main.py` to `settings.cors_origins` and `settings.cors_allow_credentials`.
3. **Read-only Costs & Contracts local summary endpoint & dashboard card (`src/api/main.py`, `src/main.py`, `dashboard.html`)**
   - Added `GET /api/v1/local/costs-contracts/summary` on both FastAPI apps exposing preloaded clause families, service child page types, optional `output/full_scale/summary.json` status, and local service URLs (`SEARCH_SILO_LOCAL_URL`, `WATERFALL_LOCAL_URL`).
   - Added a `Costs & Contracts Local Research Summary` card in `dashboard.html` with safe DOM APIs (`textContent`/`createElement`/`createTextNode`, zero `innerHTML`) and links to local Search Silo (`:8081`) and Waterfall Studio (`:8082/v2/studio`).
4. **Gate 2 schema fidelity `@graph` / list `@type` extraction (`src/validation_gates.py`)**
   - Recursively extracted `@type` values across dict, list, and `@graph` JSON-LD payloads in `GateRegistry._gate_schema_fidelity`.
5. **Regression tests (`tests/test_root_cli_dashboard_and_security.py`)**
   - Added 32 tests covering CLI `--host` default, pSEO path-traversal & XSS escaping, CORS credentials/origins on both apps, `/api/v1/local/costs-contracts/summary` (including corrupt JSON & URL scheme guard), `/dashboard` rendering, and Gate 2 schema extraction.

## Verification Evidence

- Command: `.\venv\Scripts\python.exe -m pytest tests/test_root_cli_dashboard_and_security.py tests/test_local_framework_hardening.py -v`
- Observed result: `43 passed, 5 warnings in 122.62s (0:02:02)` (32 new tests + all 11 Wave 1 regression tests).
- Zero GCP or paid API calls; zero unrelated files staged.
