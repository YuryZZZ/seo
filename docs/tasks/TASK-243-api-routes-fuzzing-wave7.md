# TASK-243 — Root API Routes Malformed-Input & Fuzzing Wave 7 (`local_seo`, `pseo`, `image_optimizer`, `video_seo`, `webhooks`)

- **Wave**: 21 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/pseo.py`
  - `tests/test_api_routes_fuzzing_wave7.py`

## Summary
- Caught & fixed a real non-finite float silent-corruption defect in `src/api/routes/pseo.py`: `POST /api/v1/pseo/bulk` accepted `NaN`/`Infinity` inside `dataset` rows and returned HTTP `200` with nullified fields. Added recursive `_ensure_finite_dataset()` rejecting any non-finite float with HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
- Added 174 fuzz tests across all 20 endpoints of `local_seo`, `pseo`, `image_optimizer`, `video_seo`, and `webhooks` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave7.py tests/test_api_pseo.py -q`
  - Exit `0`: **`177 passed in 16.70s`** (`0 failed`, `0 skipped`, `0 warnings`).
