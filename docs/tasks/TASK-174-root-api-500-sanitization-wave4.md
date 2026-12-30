# TASK-174 — Root API 500 Error-Detail Sanitization Wave 4 (`entity_embedding`, `server_timing`, `video_seo`, `pagerank`, `orchestration`)

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:19Z)
- **Owner:** `neon-1` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `src/api/routes/{entity_embedding,server_timing,video_seo,pagerank,orchestration}.py`: sanitized all 18 5xx `HTTPException` paths (`except HTTPException: raise`, internal `logger.error(..., exc_info=True)`, generic 500/503 details) while preserving 400 validation errors and 200 structured partial-failure responses.
- `tests/test_api_server_timing.py`: updated 4 500 tests to assert sanitized details with zero raw exception leakage.
- `tests/test_api_routes_error_sanitization_wave4.py` (new, 12 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_api_routes_error_sanitization_wave4.py tests/test_api_entity_embedding.py tests/test_api_server_timing.py tests/test_api_video_seo.py tests/test_api_pagerank.py tests/test_api_orchestration.py -q` -> **EXIT 0**: `164 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
