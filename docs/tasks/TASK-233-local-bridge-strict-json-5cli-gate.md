# TASK-233 — Strict RFC-8259 `allow_nan=False` on `scripts/local_bridge_e2e.py` + 5-CLI Strict JSON Gate

- **Wave**: 19 (`neon-4`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_bridge_e2e.py`
  - `tests/test_local_bridge_e2e.py`

## Summary
- Added `allow_nan=False` to all 4 `json.dumps(...)` calls in `scripts/local_bridge_e2e.py`.
- Added `TestFiveCoreLocalOperatorClisStrictJsonGate` in `tests/test_local_bridge_e2e.py` verifying that ALL 5 core local operator CLIs (`local_doctor.py`, `run_local_test_suite.py`, `validate_costs_contracts_outputs.py`, `local_bridge_e2e.py`, `run_local_stack.py`) pass `allow_nan=False` on every `json.dumps(...)` call (`10/10`), plus a runtime non-finite float rejection test.

## Verification Evidence
- `python -m pytest tests/test_local_bridge_e2e.py -q`
  - Exit `0`: **`8 passed in 28.01s`** (`0 failed`, `0 skipped`, `0 warnings`).
