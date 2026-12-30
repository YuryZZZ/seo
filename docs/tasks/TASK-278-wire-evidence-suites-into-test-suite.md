# TASK-278 — Wire All 7 Product Sprint 1–2 Evidence Suites into `scripts/run_local_test_suite.py`

- **Sprint**: Product Sprint 3 (`neon-4`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/run_local_test_suite.py`
  - `tests/test_run_local_test_suite.py`

## Summary
- Added `evidence_interview_and_l4_904` step (`profiles=("fast", "full")`) covering all 7 evidence/interview/L4-904 suites (`fast=9` steps, `full=13` steps).

## Verification Evidence
- `python -m pytest tests/test_run_local_test_suite.py -q` → **`9 passed in 3.87s`**.
- Worker live proof: `python scripts/run_local_test_suite.py --profile fast --step evidence_interview_and_l4_904 --json` → Exit `0`, **`94 passed in 24.55s`**.
