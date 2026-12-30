# TASK-232 — Root `scripts/` Final Cleanup (`SyntaxError`, `utcnow`, `urlparse`, `run_local_stack` Strict JSON) -> Absolute 0/50

- **Wave**: 19 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/coverage_report.py`
  - `scripts/generate_tania_ad_campaign.py`
  - `scripts/build_full_scale_cost_contracts.py`
  - `scripts/generate_costs_contracts_drafts.py`
  - `scripts/run_local_stack.py`
  - `tests/test_local_scripts_zero_utcnow_gate.py`

## Summary
- Fixed escaped docstring/string `SyntaxError` in `scripts/coverage_report.py`.
- Replaced final 2 `datetime.utcnow()` calls in `scripts/generate_tania_ad_campaign.py` with `datetime.now(timezone.utc)`.
- Guarded `urlparse()` + `.port` in `scripts/build_full_scale_cost_contracts.py` and `scripts/generate_costs_contracts_drafts.py`.
- Enforced `allow_nan=False` in `scripts/run_local_stack.py`.
- Dropped both legacy allowlists in `tests/test_local_scripts_zero_utcnow_gate.py` (18 tests) enforcing strictly **`0` `SyntaxError`, `0` `utcnow()`, `0` `utcfromtimestamp()`, `0` `HTTP_422_UNPROCESSABLE_ENTITY`, and `0` unguarded `urlparse`/`urlsplit` across all 50+ git-tracked `scripts/**/*.py` files**.

## Verification Evidence
- `python -m pytest tests/test_local_scripts_zero_utcnow_gate.py tests/test_local_stack_launcher.py -q`
  - Exit `0`: **`27 passed in 25.45s`** (`0 failed`, `0 skipped`, `0 warnings`).
