# TASK-245 — Root API Routes Malformed-Input & Fuzzing Wave 8 (`cdn`, `edge_prerender`, `mobile`, `server_timing`, `inp_loaf`)

- **Wave**: 21 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/routes/inp_loaf.py`
  - `src/api/routes/server_timing.py`
  - `tests/test_api_routes_fuzzing_wave8.py`

## Summary
- Caught & fixed 2 real non-finite float silent-corruption defects:
  - `src/api/routes/inp_loaf.py`: rejected non-finite `timestamp_ms`, `subpart_timings.*`, and `associated_loaf_entries` with HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
  - `src/api/routes/server_timing.py`: rejected non-finite `ttfb_ms`, `threshold_slow_server_ms`, `hints[*].transfer_size_kb`, and `critical_chain[*].{duration_ms,transfer_size_kb}` with HTTP `422` (`HTTP_422_UNPROCESSABLE_CONTENT`).
- Added 168 fuzz tests across all 20 endpoints of `cdn`, `edge_prerender`, `mobile`, `server_timing`, and `inp_loaf` (`0` HTTP 500s, `0` leaks).

## Verification Evidence
- `python -m pytest tests/test_api_routes_fuzzing_wave8.py tests/test_api_server_timing.py tests/test_api_inp_loaf.py -q`
  - Exit `0`: **`238 passed in 48.63s`** (`0 failed`, `0 skipped`, `0 warnings`).
