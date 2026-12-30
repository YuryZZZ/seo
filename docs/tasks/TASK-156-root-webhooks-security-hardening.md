# TASK-156 — Root SEO/GEO API Webhook SSRF Protection, Secret-in-Query Removal & Bounded Ledger

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** `Wave4-Neon-3` (verified & committed by Orchestrator)

## Summary of Changes

1. **`src/api/webhooks.py`**
   - Added SSRF URL validation rejecting non-`http`/`https` schemes, empty hostnames, embedded userinfo credentials, and private/link-local/metadata/non-global IPs (with explicit `ALLOW_LOCAL_WEBHOOKS=1` opt-in for local loopback development/tests).
   - Disabled automatic redirects (`follow_redirects=False`) on `httpx.AsyncClient` webhook POSTs to prevent 3xx SSRF bypasses.
   - Added missing `List` import from `typing` so `typing.get_type_hints(WebhookDispatcher.list_deliveries)` resolves cleanly.
   - Bounded `self._deliveries` with configurable `max_entries` oldest-eviction to prevent unbounded memory growth.
2. **`src/api/routes/webhooks.py`**
   - Removed secret-in-query-string leakage on `/api/v1/webhooks/deliveries/{delivery_id}/redrive` and `/api/v1/webhooks/dlq/{delivery_id}/redrive`: accepts `secret` via JSON request body (`WebhookRedriveRequest`) or `X-Webhook-Secret` header and rejects `?secret=...` in URL query parameters with HTTP `400`.
3. **Regression Tests (`tests/test_webhooks_security_hardening.py`, new)**
   - Covers SSRF scheme/credential/metadata/private IP blocking, loopback opt-in, `follow_redirects=False`, `get_type_hints`, bounded delivery eviction, and redrive secret header/body vs query rejection.

## Verification Evidence

- Command: `.\venv\Scripts\python.exe -m pytest tests/test_webhooks_security_hardening.py tests/test_job_progress_and_webhooks.py tests/test_webhook_dlq_and_ledger.py tests/test_webhook_dlq_and_sse_streaming.py -q`
- Result: exit `0`, **`141 passed, 1 warning in 58.29s`**.
- Secret scan on diff: `0` matches. Zero GCP / cloud deploy / paid API calls.
