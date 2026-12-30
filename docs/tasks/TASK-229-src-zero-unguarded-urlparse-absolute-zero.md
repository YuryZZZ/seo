# TASK-229 — Eliminate Final 2 Legacy `urlparse`/`urlsplit` Sites in `src/` -> Absolute 0/819

- **Wave**: 19 (`neon-1`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/api/main.py`
  - `src/api/webhooks.py`
  - `tests/test_src_zero_unguarded_urlparse_gate.py`

## Summary
- Guarded `urlparse(raw)` + `.port` + control chars in `src/api/main.py` (`_resolve_local_service_url`) and `urlsplit(url)` in `src/api/webhooks.py` (`validate_webhook_url`).
- Removed `LEGACY_API_INFRA_ALLOWLIST` from `tests/test_src_zero_unguarded_urlparse_gate.py` so the gate enforces **strictly `0` unguarded `urlparse`/`urlsplit` calls across ALL 819 git-tracked `src/**/*.py` files (`49/49` guarded, zero exclusions)**, plus 13 new malformed-URL unit tests.

## Verification Evidence
- `python -m pytest tests/test_src_zero_unguarded_urlparse_gate.py tests/test_webhooks_security_hardening.py tests/test_root_cli_dashboard_and_security.py -q`
  - Exit `0`: **`133 passed in 32.44s`** (`0 failed`, `0 skipped`, `0 warnings`).
