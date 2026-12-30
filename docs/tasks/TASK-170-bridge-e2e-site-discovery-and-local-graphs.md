# TASK-170 — Extend 3-App Local E2E Bridge for `POST /v2/site-discovery` & `GET /v2/local-graphs`

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:12Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/local_bridge_e2e.py`: added generalized `_loopback_http_request()` and extended `verify_waterfall_local_http_endpoints()` with:
  - `POST /v2/site-discovery`: deterministic HTTP 200 JSON (`site_discovery_v1`, `zero_gcp: true`, `zero_network: true`, non-empty `plan`) + 3/3 HTTP 400 malformed rejections (`empty_object`, `malformed_json`, `invalid_url`).
  - `GET /v2/local-graphs`: HTTP 200 JSON (`status: "ok"`, `read_only: true`, `graph_count >= 2`, `all_ready: true`, `article_masterpiece` & `five_model_council`).
- `tests/test_local_bridge_e2e.py`: extended both E2E tests to assert `site_discovery` and `local_graphs` checks.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_local_bridge_e2e.py -q` -> **EXIT 0**: `6 passed`.
- Worker also verified `python scripts/local_bridge_e2e.py --json` -> **EXIT 0** (`all_ok: true`, `errors: []`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
