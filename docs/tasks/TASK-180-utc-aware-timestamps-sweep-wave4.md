# TASK-180 — Root `src/` Subpackages Python 3.12 Timezone-Aware UTC Sweep Wave 4

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:24Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- Eliminated 35 `datetime.utcnow()` calls across 8 subpackage modules (`src/db/models.py` — also migrated `declarative_base` to `sqlalchemy.orm`, `src/utils/helpers.py`, `src/utils/webhook_handler.py`, `src/recovery/error_aggregator.py`, `src/recovery/dead_letter_queue.py`, `src/competitor/models.py`, `src/backlinks/analyzer.py`, `src/webhooks/manager.py`), normalizing mixed naive/aware timestamp comparisons.
- `tests/test_utc_aware_timestamps_sweep_wave4.py` (new, 15 tests): AST zero-`.utcnow`/`.utcfromtimestamp` guard across all 8 modules + runtime UTC checks under `-W error::DeprecationWarning`.

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_utc_aware_timestamps_sweep_wave4.py -W error::DeprecationWarning -q` -> **EXIT 0**: `15 passed`.
- Worker also verified `test_api_backlinks`, `test_job_progress_and_webhooks`, `test_webhook_dlq_and_ledger`, `test_utc_aware_timestamps_sweep` -> **EXIT 0**: `79 passed`.

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
