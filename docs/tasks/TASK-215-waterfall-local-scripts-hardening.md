# TASK-215 — Waterfall Committed Local Scripts Malformed-Input & Non-Finite JSON Hardening

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:24Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- Hardened all 6 local Waterfall scripts (`local_cms_exporter.py`, `local_generate_article.py`, `local_quality_benchmark.py`, `local_smoke_demo.py`, `local_graph_endpoints.py`, `local_llm_router.py`) against malformed IPv6/ports/control chars in `urlsplit()`, null-byte paths, corrupt/non-finite JSON constants (`NaN`/`Infinity`), non-dict payloads, and enforced `allow_nan=False` output serialization.
- Added `waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_scripts_hardening.py` (14 tests incl. AST zero-unguarded `urlparse`/`urlsplit` guard across all 6 scripts).

## Observed Verification (Local PC Only)
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_scripts_hardening.py waterfall-content-os/waterfall-content-os/tests/test_local_cms_exporter.py waterfall-content-os/waterfall-content-os/tests/test_local_graph_endpoints.py -q` -> **EXIT 0**: `22 passed`.
- Worker also verified with `test_local_generate_article.py` (`32 passed`) and `test_local_cms_and_graph_hardening.py` + `test_local_runtime_hardening.py` (`17 passed`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
