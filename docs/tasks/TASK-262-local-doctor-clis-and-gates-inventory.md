# TASK-262 — Enhance `scripts/local_doctor.py` with Local CLIs & Master Gates Inventory Check

- **Wave**: 25 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_doctor.py`
  - `tests/test_local_doctor.py`

## Summary
- Added `check_local_clis_and_gates()` (8th doctor check) to `scripts/local_doctor.py` verifying existence, clean AST parse, `0` `datetime.utcnow()`/`utcfromtimestamp()`, and `100%` `allow_nan=False` across all 8 local operator CLIs plus clean AST parse of all 6 master gate test suites.
- Extended `tests/test_local_doctor.py` (6 tests) with failure-injection checks for missing files, `SyntaxError`, `datetime.utcnow()`, and non-strict `json.dumps()`.

## Verification Evidence
- `python -m pytest tests/test_local_doctor.py -q && python scripts/local_doctor.py --json`
  - Exit `0`: **`6 passed in 1.47s`**, `local_doctor` JSON `status="ok"`, `ok=true`, `clis_checked=8`, `gates_checked=6`, `hygiene_violations=[]` (`501.37ms`).
