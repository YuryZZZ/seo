# TASK-247 — Root API Routes Malformed-Input & Fuzzing Wave 9 (`ab_testing`, `agents`, `audit`, `automation`, `cwv_rum`)

- **Wave**: 22 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/ab_testing.py`
  - `src/api/routes/cwv_rum.py`
  - `tests/test_api_routes_fuzzing_wave9.py`

## Summary
- Caught & fixed critical HTTP 500 + store-poisoning & non-finite float defects:
  1. `src/api/routes/ab_testing.py`: `POST /api/v1/ab-test` with `traffic_split: NaN/Infinity` crashed HTTP 500 and poisoned `_ab_tests_store`, and `/evaluate?rollback_threshold=NaN/Infinity` accepted non-finite thresholds → guarded with `math.isfinite()` returning HTTP `422`.
  2. `src/api/routes/cwv_rum.py`: added recursive `_ensure_finite_floats()` across all 4 POST endpoints (`/audit-interaction`, `/audit`, `/audit-loaf`, `/aggregate`) returning HTTP `422`.
- Added 116 fuzz tests across all 25 endpoints of `ab_testing`, `agents`, `audit`, `automation`, and `cwv_rum` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave9.py tests/test_ab_testing.py tests/test_api_automation.py -q`
  - Exit `0`: **`134 passed in 46.19s`** (`0 failed`, `0 skipped`, `0 warnings`).
