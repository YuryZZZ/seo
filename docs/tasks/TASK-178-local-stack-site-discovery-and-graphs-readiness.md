# TASK-178 — Local Stack Readiness Coverage for `POST /v2/site-discovery` & `GET /v2/local-graphs`

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:17Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/run_local_stack.py`: extended `check_waterfall_v2()` in-process `--check` probe to verify `POST /v2/site-discovery` (deterministic 200 JSON, `site_discovery_v1`, `zero_gcp: true`, `zero_network: true`, non-empty `plan.discovery_questions`) and `GET /v2/local-graphs` (200 JSON, `all_ready: true`, `graph_count >= 2`).
- `tests/test_local_stack_launcher.py`: extended `TestCheckModeInProcess` to assert the new `site_discovery` and `local_graphs` readiness checks and detail fields.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_local_stack_launcher.py -q` -> **EXIT 0**: `9 passed`.
- Worker also verified `run_local_stack.py --check --json` and `run_local_stack.py --bridge-check --json` -> both **EXIT 0** (`all_ok: true`, `zero_gcp: true`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
