# TASK-236 — Root API Routes Malformed-Input & Fuzzing Wave 4 (`cwv`, `decay`, `entity_embedding`, `eeat`, `geo`)

- **Wave**: 20 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/cwv.py`
  - `tests/test_api_routes_fuzzing_wave4.py`

## Summary
- Caught & fixed a real non-finite float defect in `src/api/routes/cwv.py`: `POST /api/v1/cwv/diagnose` previously accepted `Infinity`/`NaN` floats and returned HTTP `200` with corrupted `"value": null` and `"INP: infms"`. Added `math.isfinite()` guards across all 5 CWV float metrics (`lcp_ms`, `inp_ms`, `cls`, `fcp_ms`, `ttfb_ms`) returning clean HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
- Added 184 fuzz tests across all 17 endpoints of `cwv`, `decay`, `entity_embedding`, `eeat`, and `geo` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave4.py tests/test_api_cwv.py -q`
  - Exit `0`: **`202 passed in 40.11s`** (`0 failed`, `0 skipped`, `0 warnings`).
