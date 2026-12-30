# TASK-214 — Root `src/` Non-API Core Modules Malformed-URL Hardening Wave 1 (`16` Sites Guarded)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:19Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- Hardened 16 `urlparse()` / `urljoin()` sites across 6 top-level core SEO modules: `src/technical_seo.py`, `src/link_analyzer.py`, `src/technical_seo_auditor.py`, `src/auditor.py`, `src/schema_engineer.py`, `src/image_seo.py` (rejecting non-strings, blank/control chars, malformed IPv6, and invalid/out-of-range ports).
- `tests/test_src_core_malformed_url_hardening.py` (new, 78 tests incl. AST zero-unguarded guard across all 6 hardened files).
- Remaining tracked non-API `src/` modules with unguarded `urlparse`/`urlsplit`: 12 modules (21 calls).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_src_core_malformed_url_hardening.py -q` -> **EXIT 0**: `78 passed` (`0 warnings`).
- Worker also verified with `test_crawl_budget`, `test_multimedia_seo`, `test_schema_engineer_integration` -> **EXIT 0**: `93 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
