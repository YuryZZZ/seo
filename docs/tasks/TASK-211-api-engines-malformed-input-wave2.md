# TASK-211 — Root Remaining `src/api/*_engine.py` Malformed-URL Hardening Wave 2 (`0` Unguarded `urlparse`/`urlsplit` Remaining)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T16:07Z)
- **Owner:** `neon-3` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/{analytics_engine,backlink_toxicity_engine,dom_rendering_engine,edge_prerender_engine,server_timing_engine}.py`: guarded all remaining `urlparse()`/`.port` sites against non-strings, control chars, malformed IPv6, and invalid ports.
- `tests/test_api_engines_malformed_input_wave2.py` (new, 57 tests: unit + route-level tests across all 5 engines + full-directory AST gate proving `0` unguarded `urlparse()`/`urlsplit()` calls remain across all `src/api/*_engine.py` modules).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_engines_malformed_input_wave2.py -q` -> **EXIT 0**: `57 passed`.
- Worker also verified all 5 paired route suites -> **EXIT 0**: `221 passed, 1 warning`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
