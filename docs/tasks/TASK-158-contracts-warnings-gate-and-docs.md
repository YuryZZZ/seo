# TASK-158 — Waterfall Contracts Lint Precision (`W4`/`W5` Triage), `--fail-on` CI Gate & Harness Documentation

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** Wave 4 `Wave4-Neon-5` (Orchestrator verified)

## Summary of Changes

1. **`waterfall-contracts/scripts/contract_report.py` (`+176/-` lines)**
   - Refined `W4`/`W5` lint heuristics to eliminate structural false positives while retaining genuine grounding warnings (total warnings reduced from `30` to `23`: `W1=0, W2=0, W3=0, W4=2, W5=21, W6=0`; `dangling_reads=0`, `reads_of_uncontracted_columns=0`):
     - `_is_json_ld_path()` skips Schema.org `json_ld.*` subtrees (`L4-910` `json_ld.@graph`, `itemListElement`, `citation`).
     - `_is_passthrough_first_party_evidence()` recognizes `L1-000.first_party_evidence` pass-through objects carrying `source`.
     - Tracks `parent_has_source_ref` so nested string arrays inside an already-grounded item object (`L3-901` `items[].proof_candidates`) are not double-flagged for `W4`.
   - Added `--fail-on` CLI option (`parse_fail_on()`) accepting comma-separated/repeated warning codes (e.g. `--fail-on W2,W6`), exiting `1` when any named warning code has count > 0, exiting `2` on invalid codes, and preserving exit `0` by default when omitted.
   - Added optional `--spec` auto-discovery (`_resolve_spec_path()`) so `--contracts contracts --fail-on W2,W6 --json` works out of the box.
2. **`waterfall-contracts/README.md` (`+21/-` lines)**
   - Documented exact working commands for `validate_contracts.py`, `contract_report.py` (including `--json` and `--fail-on W2,W6`), and the offline 60-column `--echo` harness.
3. **Regression Tests (`waterfall-contracts/tests/test_contract_warnings_gate.py`, new)**
   - Covers `json_ld.*` / `L1-000.first_party_evidence` non-false-positives, genuine warning preservation, `--fail-on W2,W6` exit `0`, failing code exit `1`, invalid code exit `2`, and default exit `0`.
4. **Contract Spec Immutability Preserved**
   - `waterfall-contracts/contracts/L*.json` and all 4 production specs remained untouched (`pending_changes=0 | errors=0`).

## Verification Evidence

- `unittest discover -s tests` (from `waterfall-contracts`): exit `0`, **`Ran 224 tests in 16.121s — OK`**.
- `scripts/validate_contracts.py`: exit `0`, **`60 passed, 0 failed`**.
- `scripts/contract_report.py --contracts contracts --fail-on W2,W6 --json`: exit `0`, `dangling_reads: []`, `warning_counts: {W1: 0, W2: 0, W3: 0, W4: 2, W5: 21, W6: 0}`.
- `patch_and_validate_waterfall_v4_8_17_spec.py --check-only`: exit `0`, **`[PASS]` on all 4 production specs (`pending_changes=0 | errors=0`)**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
