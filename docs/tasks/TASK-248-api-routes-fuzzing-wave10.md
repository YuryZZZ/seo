# TASK-248 — Root API Routes Malformed-Input & Fuzzing Wave 10 (`framework`, `geo_optimizer`, `health`, `jobs`, `local_preload`)

- **Wave**: 22 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/framework.py`
  - `src/api/routes/health.py`
  - `src/api/routes/jobs.py`
  - `src/api/routes/local_preload.py`
  - `tests/test_api_routes_fuzzing_wave10.py`

## Summary
- Caught & fixed 4 real route defects:
  1. `src/api/routes/framework.py`: added `_validate_optional_path()` rejecting null bytes & control chars with HTTP `400` and wrapped both POST routes in sanitized HTTP `500` logging handlers.
  2. `src/api/routes/health.py`: sanitized `semantic_similarity_error` on `GET /api/v1/metrics` instead of leaking raw `str(e)`.
  3. `src/api/routes/jobs.py`: added guarded `_validate_optional_webhook_url()` rejecting malformed IPv6/port/scheme/control-char webhook URLs with HTTP `400`.
  4. `src/api/routes/local_preload.py`: added `parsed.port` range (`1..65535`) and control-char validation to `_normalize_domain()`.
- Added 112 fuzz tests across all 22 endpoints of `framework`, `geo_optimizer`, `health`, `jobs`, and `local_preload` (`0` unhandled HTTP 500s, `0` leaks).
- Completes **55/55 (100%) Root API route module fuzzing coverage** across Waves 1–12.

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave10.py tests/test_src_zero_unguarded_urlparse_gate.py -q`
  - Exit `0`: **`128 passed in 40.05s`** (`0 failed`, `0 skipped`, `0 warnings`).
