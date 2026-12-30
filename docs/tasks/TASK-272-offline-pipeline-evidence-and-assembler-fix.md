# TASK-272 — Fix `assemble_masterpiece_deliverable.py:2531` `NameError` + Wire Evidence Ingestion into `scripts/local_run_offline_pipeline.py`

- **Sprint**: Product Sprint 2 (`neon-3`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/assemble_masterpiece_deliverable.py`
  - `scripts/local_run_offline_pipeline.py`
  - `tests/test_local_run_offline_pipeline.py`

## Summary
- Fixed pre-existing `NameError: _validated_site_base_url` -> `_validated_public_origin(raw_base)` in `assemble_masterpiece_deliverable.py:2531`.
- Added `--evidence-file` and repeatable `--site-files` to `scripts/local_run_offline_pipeline.py`, chaining `site_evidence_crawler` → `evidence_interview_engine` → `local_generate_article.py --evidence-file` → `l4_904_evidence_gate.evaluate_evidence_readiness`, recording `l4_904_status`/`l6_501_score`/`l6_502_status` in `pipeline_report.json` and SHA-256 packaging `l4_904_evidence_gate.json` in `handoff_bundle`.
- Extended `tests/test_local_run_offline_pipeline.py` to 17 tests.

## Verification Evidence
- `python -m pytest tests/test_local_run_offline_pipeline.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`35 passed in 25.10s`** (`0 failed`, `0 skipped`, `0 warnings`).
