# TASK-158 — Waterfall Contracts Lint Precision (`W4`/`W5`), `--fail-on` CI Gate & Harness Docs

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** `Wave4-Neon-5` (verified & committed by Orchestrator)

## Summary of Changes

1. **`waterfall-contracts/scripts/contract_report.py`**
   - Refined `W4`/`W5` heuristics to eliminate structural false positives without mutating `contracts/L*.json`:
     - Schema.org JSON-LD subtrees under `json_ld` (`L4-910`) are not flagged for missing `source_ref`.
     - `L1-000.first_party_evidence` pass-through user-input evidence objects carrying `source` are not flagged for `W5`.
     - Nested string arrays inside already-grounded item objects carrying `source_ref` (`L3-901` `items[].proof_candidates`) are not flagged for `W4`, while genuine top-level ungrounded arrays remain flagged.
   - Added `--fail-on` CLI option (comma-separated warning codes, e.g. `--fail-on W2,W6`) returning exit `1` when any named code has count `> 0`, exit `2` on invalid codes, and preserving exit `0` when omitted.
   - Enabled automatic `--spec` path discovery so `scripts/contract_report.py --contracts contracts --fail-on W2,W6 --json` works out of the box.
2. **`waterfall-contracts/README.md`**
   - Documented exact working commands for `validate_contracts.py`, `contract_report.py --fail-on W2,W6`, and the offline 60-column `--echo` harness.
3. **Regression Tests (`waterfall-contracts/tests/test_contract_warnings_gate.py`, new)**
   - Covers `json_ld.*` and `L1-000.first_party_evidence` precision, genuine warning retention, and `--fail-on` exit code behavior.

## Verification Evidence

- `unittest discover -s tests` (from `waterfall-contracts/`): **`Ran 224 tests in 16.053s — OK`** (exit `0`).
- `validate_contracts.py` against `full_v3_clean_60col_production_spec.json`: **`60 passed, 0 failed`** (exit `0`).
- `contract_report.py --contracts contracts --fail-on W2,W6 --json`: exit `0` (`W2=0, W6=0`, coverage `60/60 = 100.0%`).
- `patch_and_validate_waterfall_v4_8_17_spec.py --check-only`: **4/4 specs `[PASS] pending_changes=0 | errors=0`** (exit `0`).
- Zero changes to `contracts/L*.json`. Secret scan on diff: `0` matches. Zero GCP / cloud deploy / paid API calls.
