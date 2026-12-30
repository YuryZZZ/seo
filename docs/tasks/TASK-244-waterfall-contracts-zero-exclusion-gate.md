# TASK-244 — Tighten Waterfall + Contracts Strict JSON Gate to 17/17 Zero Exclusions & Wire into `run_local_test_suite.py`

- **Wave**: 21 (`neon-4`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `tests/test_waterfall_local_strict_json_gate.py`
  - `scripts/run_local_test_suite.py`
  - `tests/test_run_local_test_suite.py`

## Summary
- Removed `LEGACY_CONTRACTS_NON_STRICT_JSON_CAPS` from `tests/test_waterfall_local_strict_json_gate.py` so the gate enforces **100% `allow_nan=False` across all 13 local Waterfall scripts + all 4 `waterfall-contracts/scripts/*.py` files (`17/17`, zero exclusions)**.
- Wired `tests/test_waterfall_local_strict_json_gate.py` into `scripts/run_local_test_suite.py`'s `repo_master_ast_gates` step (`--profile fast` & `--profile full`) and updated `tests/test_run_local_test_suite.py`.

## Verification Evidence
- `python -m pytest tests/test_waterfall_local_strict_json_gate.py tests/test_run_local_test_suite.py tests/test_operator_docs_and_ps1_modes.py -q`
  - Exit `0`: **`22 passed in 15.17s`** (`0 failed`, `0 skipped`, `0 warnings`).
- Worker live proof: `python scripts/run_local_test_suite.py --profile fast --step repo_master_ast_gates --json` → Exit `0`, **`43 passed in 38.84s`**.
