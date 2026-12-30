# TASK-144: Fix `contract_report.py` false positives, `L5-908` W2 defect, and offline 60-column harness CLI

- **Status**: DONE
- **Phase**: VALIDATED (Committed locally on `master`)
- **Priority**: HIGH
- **Created**: 2026-12-30T10:28:00Z
- **Completed**: 2026-12-30T11:07:00Z
- **Owner**: Wave2-Neon-3 (`40c2e155`, `3555900e`, `6774cc11`) + Orchestrator verification

## Goal
Eliminate false-positive `.status` dangling reads and array-item `W6` warnings in `waterfall-contracts/scripts/contract_report.py`, fix the real `W2` rule defect in `L5-908`, and make `harness/runner.py` and `harness/evaluate.py` run all 60 columns (L1–L7) completely offline with `--contracts contracts --echo` and zero LLM API keys.

## Changes (Scoped Files)
1. `waterfall-contracts/scripts/contract_report.py` (`+8/-1`):
   - Added `_all_output_props()` reading full `output_schema.properties` (including `status`/`missing`) and validated `_data_flow()` dangling reads against `_all_output_props()` while keeping `_output_props()` for `edges` and `unread_outputs`. Eliminated all 6 false-positive `.status` dangling reads.
   - Added `"[]" not in path` guard to `_lint_contract()` `W6` check so required numeric fields inside array item schemas are not falsely flagged while top-level non-nullable numbers remain flagged (`W6: 13 -> 0`).
2. `waterfall-contracts/contracts/L5.json` (`+1/-1`):
   - Fixed `L5-908` (`video_scene_storyboard_json`) `system_instruction.rules[1]` to reference declared reads (`L5-907.items` and each beat's `source_ref`) instead of undeclared `L4-901.value` (`W2: 1 -> 0`).
   - Follow-up note for Wave 3: align `_column_contract_patches()["L5-908"]["rules_override"]` in `waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py` before any future `--sync-contracts` run.
3. `waterfall-contracts/harness/runner.py` (`+47/-11`):
   - Updated `--contracts` to `nargs="+"`, added `_stage_sort_key()` and `_expand_contract_paths()` so directories expand to numerically sorted `L1.json..L7.json`, and stripped `_`-prefixed case metadata keys.
4. `waterfall-contracts/harness/evaluate.py` (`+41/-14`):
   - Added offline `--echo` mode (`writer_model_for=_echo_model_for`, bypassing `EVAL_WRITER_*` env vars) and directory-aware contract loading via `runner._load_columns()`.
5. `waterfall-contracts/tests/test_contract_report_and_offline_harness.py` (new, 8 tests):
   - Covers `0` dangling reads / `W2 == 0` / `W6 == 0`, `status` read vs output boundary, `W6` array-item vs top-level behavior, `validate_contracts.py` `60 passed, 0 failed`, and offline 60-column `harness.runner` + `harness.evaluate` `--echo` CLI runs.

## Observed Verification (Orchestrator Direct)
- `Push-Location waterfall-contracts; python -m unittest discover -s tests` → **`Ran 199 tests in 113.547s — OK (skipped=1)`** (exit `0`; pre-existing skip when `spec/spec.json` is absent).
- `python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **`60 passed, 0 failed`** (`L1: 10`, `L2: 6`, `L3: 5`, `L4: 14`, `L5: 14`, `L6: 7`, `L7: 4`, exit `0`).
- `python scripts/contract_report.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **`TOTAL 60/60 (100.0%)`**, **`0 dangling reads`**, **`W2: 0`**, **`W6: 0`** (exit `0`).
- `python waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → **`[PASS]` on all 4 production specs (`pending_changes=0 | errors=0`)** (exit `0`).
- Offline CLI smoke checks (`harness.runner --contracts contracts --case cases/sample_synthetic_case.json --echo` and `harness.evaluate --contracts contracts --cases cases/sample_synthetic_case.json --echo`) → exit `0`, `60/60` columns schema-pass & clean.

## Duplicate-Doc Audit & Follow-Up Status
- **Canonical task doc**: Confirmed `docs/tasks/TASK-144-contracts-report-l5-908-offline-harness.md` does not exist in `docs/tasks/`; this file (`TASK-144-contracts-report-l5-and-offline-harness.md`) is the sole canonical TASK-144 doc and was retained.
- **Local commit readiness**: TASK-144 scoped files are ready (already committed locally on `master`); ready for orchestrator selective staging/commit of any doc updates.
- **`patch_and_validate` L5-908 follow-up**: Alignment of `_column_contract_patches()["L5-908"]["rules_override"]` in `waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py` is tracked as a dedicated follow-up owned by `neon-5` (TASK-148).
