# TASK-240 — Waterfall Contracts CLIs `allow_nan=False` Final Sweep -> Absolute 100% Across All 4 Scripts

- **Wave**: 21 (`neon-4`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-contracts/scripts/contract_report.py`
  - `waterfall-contracts/scripts/validate_contracts.py`
  - `waterfall-contracts/tests/test_contracts_scripts_strict_json.py`

## Summary
- Added `allow_nan=False` to all remaining `json.dumps` calls in `waterfall-contracts/scripts/contract_report.py` and `waterfall-contracts/scripts/validate_contracts.py`.
- Added 3 unittest tests in `waterfall-contracts/tests/test_contracts_scripts_strict_json.py` proving **100% `allow_nan=False` across all 4 `waterfall-contracts/scripts/*.py` files (`7/7` calls)** plus runtime `NaN`/`Infinity` rejection.

## Verification Evidence
- `python -m unittest discover -s waterfall-contracts/tests -p "test_*.py" -q`
  - Exit `0`: **`Ran 227 tests in 4.233s` — `OK`** (`0 failures`, `0 errors`, `0 skipped`).
