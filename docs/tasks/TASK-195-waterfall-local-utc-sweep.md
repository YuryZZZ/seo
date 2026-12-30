# TASK-195 — Waterfall Committed Local `scripts/*.py` Python 3.12 Timezone-Aware UTC Sweep

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:40Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- Audited all 37 clean committed `waterfall-content-os/waterfall-content-os/scripts/*.py` files -> confirmed `0` `datetime.utcnow()`, `0` `utcfromtimestamp()`, and `0` naive `datetime.now()` calls.
- Added `waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_utc_sweep.py` (40 tests: catalog guard, 37 per-script AST/source guards, and 2 offline runtime UTC checks under `-W error::DeprecationWarning`).

## Observed Verification (Local PC Only)
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_utc_sweep.py -W error::DeprecationWarning -q` -> **EXIT 0**: `40 passed`.
- Worker also verified combined with `test_local_waterfall_server.py` + `test_site_discovery.py` -> **EXIT 0**: `142 passed` (`0 warnings`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
