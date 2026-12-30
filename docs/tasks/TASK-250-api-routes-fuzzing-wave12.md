# TASK-250 — Root API Routes Malformed-Input & Fuzzing Wave 12 (`serp_volatility`, `sitemaps`, `validation`, `visual_search`, `voice_search`)

- **Wave**: 22 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/visual_search.py`
  - `src/api/routes/voice_search.py`
  - `tests/test_api_routes_fuzzing_wave12.py`

## Summary
- Caught & fixed 3 real security/reliability defects:
  1. `src/api/routes/visual_search.py`: all 4 POST endpoints leaked raw `detail=str(exc)` → added `_sanitize_error_detail()` + `logger.error(..., exc_info=True)`.
  2. `src/api/routes/voice_search.py`: all 5 POST endpoints leaked raw `detail=str(exc)` → added `_sanitize_error_detail()` + `logger.error(..., exc_info=True)`.
  3. `src/api/routes/voice_search.py`: `GET /api/v1/voice-search/standards` had no `try/except` guard → wrapped with internal logging and sanitized HTTP `500`.
- Added 168 fuzz tests across all 21 mounted endpoints of `serp_volatility`, `sitemaps`, `validation`, `visual_search`, and `voice_search` (`0` unhandled HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave12.py tests/test_api_visual_search.py tests/test_api_voice_search.py -q`
  - Exit `0`: **`210 passed in 41.05s`** (`0 failed`, `0 skipped`, `0 warnings`).
