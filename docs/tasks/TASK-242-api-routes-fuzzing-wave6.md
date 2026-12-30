# TASK-242 — Root API Routes Malformed-Input & Fuzzing Wave 6 (`cannibalization`, `competitors`, `content_gap`, `ecommerce_seo`, `information_gain`)

- **Wave**: 21 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/ecommerce_seo.py`
  - `tests/test_api_routes_fuzzing_wave6.py`

## Summary
- Caught & fixed 2 real defects in `src/api/routes/ecommerce_seo.py`:
  1. Non-finite float corruption (`price`, `rating_value`, `shipping_rate`, `review_rating`, `variants[*].price` accepting `NaN`/`Infinity` and returning HTTP `200` with bogus scoring) → added `_ensure_finite_product_floats()` returning HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
  2. Raw `detail=str(exc)` secret/traceback error-detail leak across all 3 endpoints → added `_sanitize_error_detail()`.
- Added 120 fuzz tests across all 15 endpoints of `cannibalization`, `competitors`, `content_gap`, `ecommerce_seo`, and `information_gain` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave6.py tests/test_api_ecommerce_seo.py -q`
  - Exit `0`: **`151 passed in 27.23s`** (`0 failed`, `0 skipped`, `0 warnings`).
