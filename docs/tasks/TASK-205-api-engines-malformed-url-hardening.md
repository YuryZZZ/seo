# TASK-205 — Root URL-Heavy Core Engines Malformed-URL Hardening (`redirect`, `canonical`, `sitemap`, `hreflang`, `indexnow`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:00Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/{redirect_engine,canonical_engine,sitemap_engine,hreflang_engine,indexnow_engine}.py`: guarded all 13 `urlparse()`/`urlsplit()` + `.port` sites against malformed IPv6 URLs, out-of-range ports, C0/DEL control chars, and non-strings (returning clean `ValueError` -> HTTP 400 or structured audit findings instead of HTTP 500).
- `tests/test_api_engines_malformed_url_hardening.py` (new, 87 tests: AST guard confirming 0 unguarded `urlparse()`/`urlsplit()` calls across all 5 engines + unit & FastAPI route tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_engines_malformed_url_hardening.py -q` -> **EXIT 0**: `87 passed`.
- Worker also verified all 6 paired route suites -> **EXIT 0**: `221 passed` + `22 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
