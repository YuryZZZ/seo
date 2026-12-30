# TASK-235 — Root API Routes Malformed-Input & Fuzzing Wave 3 (`canonical`, `hreflang`, `indexnow`, `redirects`, `sitemap`)

- **Wave**: 20 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/redirects.py`
  - `src/api/routes/indexnow.py`
  - `tests/test_api_routes_fuzzing_wave3.py`

## Summary
- Caught & fixed 2 real edge-case defects uncovered by fuzzing:
  - `src/api/routes/redirects.py`: rejected non-finite `hop.latency_ms` (`NaN`/`Infinity`) with HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`) instead of silently serializing `total_latency_ms: null`.
  - `src/api/routes/indexnow.py`: rejected whitespace-only URL lists with HTTP `400` instead of returning HTTP `200` with `total_urls_submitted: 0, all_succeeded: true`.
- Added 137 fuzz tests across all 17 endpoints of `canonical`, `hreflang`, `indexnow`, `redirects`, and `sitemap` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave3.py tests/test_api_redirects.py tests/test_api_indexnow.py -q`
  - Exit `0`: **`197 passed in 11.04s`** (`0 failed`, `0 skipped`, `0 warnings`).
