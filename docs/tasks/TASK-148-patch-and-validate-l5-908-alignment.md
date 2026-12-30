# TASK-148 — Align `patch_and_validate` `L5-908` `rules_override` With `waterfall-contracts/contracts/L5.json`

- **Status:** COMPLETED & VERIFIED (Local-First Wave 3)
- **Date:** 2026-12-30
- **Owner:** Wave 3 `neon-5` (quota hit 429) — completed, tested and merged locally by Orchestrator

## Summary of Changes

1. **`waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py`**
   - Updated `_column_contract_patches()["L5-908"]["rules_override"][1]` from the stale reference `L4-901.value` to the canonical contract rule in `waterfall-contracts/contracts/L5.json`:
     - Old: `"Copy narration_text verbatim from the beat's narration_text, and set narration_ref to L4-901.value when non-empty."`
     - New: `"Copy narration_text verbatim from the beat's narration_text in L5-907.items, and set narration_ref to the beat's source_ref (or L5-907.items when non-empty)."`
   - This removes the dangling `L4-901.value` read that caused `W2` warnings and keeps `--sync-contracts` / `--check-only` a no-op on the current production contracts and specs.
2. **Regression Tests (`waterfall-content-os/waterfall-content-os/tests/test_patch_and_validate_l5_908_alignment.py`)**
   - `test_l5_908_rules_override_matches_l5_contract`: exact match with `contracts/L5.json` rules and confirms no `L4-901.value` remains.
   - `test_l5_908_rules_override_triggers_zero_w2_warnings`: `contract_report._lint_contract` produces zero `W2` warnings for the patched `L5-908`.
   - `test_sync_stage_contracts_is_noop_on_current_contracts`: `sync_stage_contracts_v4_8_17` reports zero modifications on current `L1`, `L4`, `L5`, `L6` contracts.
   - `test_apply_patches_aligns_l5_908_rules_idempotently`: `apply_v4_8_17_patches` repairs a stale `L4-901.value` rule and is idempotent (second pass reports no changes).
3. **Docs (`docs/tasks/TASK-144-contracts-report-l5-and-offline-harness.md`)**
   - Added the `## Duplicate-Doc Audit & Follow-Up Status` note confirming this file is the canonical TASK-144 doc and pointing at TASK-148 for the `patch_and_validate` follow-up.

## Verification Evidence

- Command: `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_patch_and_validate_l5_908_alignment.py -q` -> exit `0`, **`4 passed`** (part of the combined `82 passed in 2.29s` run with `test_site_discovery.py`).
- Command: `python waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` -> exit `0`, **`[PASS]` on all 4 production specs** (`full_v3_clean_60col_production_spec.json`, `full_235_columns_recheck_bundle_v2_7.json`, `full_enterprise_waterfall_v4_8_audit_clean.json`, `full_enterprise_waterfall_v4_8_17_complete_review.json`) with `pending_changes=0 | errors=0`.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
