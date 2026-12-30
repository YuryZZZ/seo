# TASK-156 — Root SEO/GEO Webhook SSRF Protection, Secret-in-Query Removal & Bounded Delivery Ledger

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** Wave 4 `Wave4-Neon-3` (Orchestrator verified)

## Summary of Changes

1. **`src/api/webhooks.py` (`+259/-` lines)**
   - Added SSRF URL validation enforcing `http`/`https`, non-empty hostname, no embedded userinfo credentials, and blocking cloud metadata, link-local, private, and non-global IP targets (with explicit `ALLOW_LOCAL_WEBHOOKS=1` opt-in for loopback dev/testing).
   - Configured `httpx.AsyncClient(..., follow_redirects=False)` during webhook dispatch so 3xx redirects cannot bypass SSRF checks.
   - Fixed missing `List` typing import so `typing.get_type_hints(WebhookDispatcher.list_deliveries)` resolves cleanly without `NameError`.
   - Bounded `self._deliveries` with configurable `max_entries` (evicting oldest records when full) to prevent unbounded memory growth.
2. **`src/api/routes/webhooks.py` (`+78/-` lines)**
   - Removed HMAC shared secret leakage via URL query parameters (`?secret=...`) on `/api/v1/webhooks/deliveries/{delivery_id}/redrive` and `/api/v1/webhooks/dlq/{delivery_id}/redrive`.
   - Accepts redrive secrets via JSON request body (`WebhookRedriveRequest`) or `X-Webhook-Secret` header and rejects query-string `secret` with clear HTTP `400` guidance.
3. **Regression Tests (`tests/test_webhooks_security_hardening.py`, new)**
   - Covers SSRF rejection (schemes, userinfo, metadata/private/loopback, `ALLOW_LOCAL_WEBHOOKS=1`), `follow_redirects=False`, `get_type_hints`, bounded delivery ledger eviction, and header/body secret redrive vs `?secret=` rejection.

## Verification Evidence

- Orchestrator pytest: `.\venv\Scripts\python.exe -m pytest tests/test_job_progress_and_webhooks.py tests/test_webhooks_security_hardening.py tests/test_webhook_dlq_and_ledger.py tests/test_webhook_dlq_and_sse_streaming.py -q` -> exit `0`, **`141 passed, 1 warning in 36.07s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
