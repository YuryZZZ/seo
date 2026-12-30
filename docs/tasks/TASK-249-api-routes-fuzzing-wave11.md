# TASK-249 — Root API Routes Malformed-Input & Fuzzing Wave 11 (`news_seo`, `orchestration`, `outlines`, `podcast_seo`, `rep`)

- **Wave**: 22 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/news_seo.py`
  - `src/api/routes/orchestration.py`
  - `src/api/routes/podcast_seo.py`
  - `tests/test_api_routes_fuzzing_wave11.py`

## Summary
- Caught & fixed 3 real security/reliability defects:
  1. `src/api/routes/orchestration.py`: added recursive `_ensure_finite_payload()` rejecting `NaN`/`Infinity` in `task_data`, `images`, and `videos` with HTTP `422`.
  2. `src/api/routes/news_seo.py`: narrowed `400` to `ValueError` and logged + sanitized HTTP `500` on unexpected `Exception` across all 3 POST endpoints.
  3. `src/api/routes/podcast_seo.py`: narrowed `400` to `ValueError` and logged + sanitized HTTP `500` on `/audit` and `/rss-check`.
- Added 205 fuzz tests across all 20 endpoints of `news_seo`, `orchestration`, `outlines`, `podcast_seo`, and `rep` (`0` unhandled HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave11.py tests/test_api_news_seo.py tests/test_api_podcast_seo.py tests/test_api_orchestration.py -q`
  - Exit `0`: **`290 passed in 47.20s`** (`0 failed`, `0 skipped`, `0 warnings`).
