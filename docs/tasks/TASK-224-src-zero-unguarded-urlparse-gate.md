# TASK-224 — Global `src/` Zero-Unguarded-`urlparse`/`urlsplit` AST Master Gate

- **Wave**: 18 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `tests/test_src_zero_unguarded_urlparse_gate.py`

## Summary
- Added 4-test repo-wide AST structural gate scanning ALL `819` git-tracked `src/**/*.py` files (`git ls-files src/`):
  - Verified `47` guarded `urlparse()`/`urlsplit()` call sites inside `try/except (ValueError | Exception | BaseException)`.
  - Verified strictly `0` unguarded calls across all non-API `src/**/*.py`, all `src/api/*_engine.py`, and all `src/api/routes/*.py`.
  - Tightly bounded the only 2 pre-existing legacy API-infra sites (`src/api/main.py:93` and `src/api/webhooks.py:130`) in `LEGACY_API_INFRA_ALLOWLIST` for Wave 19 elimination.
  - Included scanner self-test confirming synthetic unguarded calls fail and guarded calls pass.

## Verification Evidence
- `python -m pytest tests/test_src_zero_unguarded_urlparse_gate.py -q`
  - Exit `0`: **`4 passed in 14.75s`** (`0 failed`, `0 skipped`, `0 warnings`).
