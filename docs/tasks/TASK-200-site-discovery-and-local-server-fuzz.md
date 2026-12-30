# TASK-200 — Waterfall `site_discovery` & `run_local_waterfall_server.py` Malformed-Input & Concurrency Fuzzing

- **Status:** DONE (local PC only, 5 real server defects caught & fixed, verified green 2026-12-30T15:48Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`:
  1. `_cors_origin_for()`: reject control chars (`<32` or `127`) and guard `urlsplit`/`port` against `ValueError` on malformed IPv6 `Origin`.
  2. `_redact_trace_secrets()`, `_redact_trace_payload()`, `_send_json()`: added `_MAX_TRACE_DEPTH = 32` (`"[TRUNCATED]"`), `_sanitize_json_value()` converting `NaN`/`±Inf` to `None`, and strict `json.dumps(..., allow_nan=False)`.
  3. `_validate_site_url_or_domain()`: reject DEL (`0x7f`) alongside C0 control chars.
  4. `dispatch_local_request()` + `do_GET()`: guard `urlsplit()` against malformed IPv6 request paths -> HTTP `400`.
  5. `do_POST()`: reject `NaN`/`Infinity` JSON constants and catch `RecursionError`/`ValueError` -> HTTP `400`.
- `waterfall-content-os/waterfall-content-os/tests/test_site_discovery_and_local_server_fuzz.py` (new, 7 tests incl. 32 concurrent loopback HTTP requests).

## Observed Verification (Local PC Only)
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_site_discovery_and_local_server_fuzz.py waterfall-content-os/waterfall-content-os/tests/test_site_discovery_endpoint.py waterfall-content-os/waterfall-content-os/tests/test_local_studio_live_loopback_e2e.py -q` -> **EXIT 0**: `20 passed`.
- Worker also verified regression (`test_local_waterfall_server`, `test_local_artifact_serving_and_traces`, `test_site_discovery`) -> **EXIT 0**: `111 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
