# TASK-163 — Expose Deterministic `site_discovery` (TASK-149) via `POST /v2/site-discovery` Local Endpoint

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:00Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`:
  - Wired `POST /v2/site-discovery` (`handle_site_discovery_request`, `_validate_site_url_or_domain`) using deterministic `site_discovery.py` (`site_discovery_v1`).
  - Validates malformed JSON/non-object bodies, empty/missing signals, malformed IPv6/non-http(s)/credentialed URLs, unsupported `site_type`, and wrong field types with HTTP `400`; rejects non-POST with HTTP `405`.
  - Returns deterministic HTTP `200` JSON with `zero_gcp: true`, `zero_network: true`, normalized `domain`/`site_base_url`, `evidence_summary`, `plan`, and metadata-only `prompt_block`.
- `waterfall-content-os/waterfall-content-os/tests/test_site_discovery_endpoint.py` (7 tests): unit validation, offline determinism with network blocked, live loopback `POST /v2/site-discovery`, CORS handling, malformed JSON `400`, and `GET` `405`.

## Observed Verification (Local PC Only)
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_site_discovery.py waterfall-content-os/waterfall-content-os/tests/test_site_discovery_endpoint.py waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_server.py -q` -> **EXIT 0**: `109 passed in 4.96s`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
