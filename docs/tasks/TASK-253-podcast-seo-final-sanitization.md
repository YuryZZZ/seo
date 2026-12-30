# TASK-253 — Close Final 2 Raw-Detail `podcast_seo.py` Endpoints + Align Legacy Test Assertions

- **Wave**: 23 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/podcast_seo.py`
  - `tests/test_api_podcast_seo.py`

## Summary
- Replaced remaining raw `detail=str(exc)` 400 passthrough on `/generate-schema` and `/generate-webvtt` with `ValueError -> 400` + `Exception -> logger.error(..., exc_info=True)` + sanitized HTTP `500` (100% of `podcast_seo.py` sanitized).
- Caught & fixed bonus `OverflowError` on non-finite segment `start_time`/`end_time` (`Infinity`/`NaN`) by adding `_ensure_finite_segments()` returning HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
- Updated 2 legacy test assertions in `tests/test_api_podcast_seo.py` to assert both `ValueError -> 400` and sanitized `500` with zero secret leakage.

## Verification Evidence
- `python -m pytest tests/test_api_podcast_seo.py tests/test_api_routes_fuzzing_wave11.py -q`
  - Exit `0`: **`253 passed in 53.96s`** (`0 failed`, `0 skipped`, `0 warnings`).
