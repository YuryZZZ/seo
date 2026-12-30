# TASK-223 — Root `tests/` Deprecation-Warning Cleanup (`datetime.utcnow()` / `HTTP_422_UNPROCESSABLE_ENTITY`)

- **Wave**: 17 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `tests/test_api_schemas.py`
  - `tests/test_decay.py`

## Summary
- Replaced all 6 remaining `datetime.utcnow()` calls across `tests/test_api_schemas.py` (3 calls) and `tests/test_decay.py` (3 calls) with timezone-aware `datetime.now(timezone.utc)`.
- Brings all 303 Python files under `tests/` to **`0`** remaining `datetime.utcnow()`, `datetime.utcfromtimestamp()`, and `HTTP_422_UNPROCESSABLE_ENTITY` hits.
- Noted 1 remaining `HTTP_422_UNPROCESSABLE_ENTITY` in `src/api/routes/schemas_validation.py:50` for Wave 18.

## Verification Evidence
- `python -m pytest tests/test_api_schemas.py tests/test_decay.py -W error::DeprecationWarning -q`
  - Exit `0`: **`13 passed in 18.16s`** (`0 failed`, `0 skipped`, `0 warnings`).
