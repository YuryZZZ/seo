# TASK-075: Webhook Dead-Letter Queue (DLQ), Delivery Audit Ledger & Failed Notification Redrive

**Status**: DONE  
**Component**: `src/api/schemas.py`, `src/api/webhooks.py`, `src/api/routes/webhooks.py`, `src/api/routes/__init__.py`, `tests/test_webhook_dlq_and_ledger.py`  
**Started**: 2026-09-06T19:22:00+01:00  
**Completed**: 2026-09-06T19:24:30+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `a12ea5b0-fca4-48c0-a764-8b4a69945499/task-16`)  
**Related**: TASK-074 (SSE Streaming & Schema Hardening), TASK-073 (Webhook Dispatch)  

---

## 1. Goal & Requirements
1. **Webhook Delivery Audit Ledger**:
   - Recorded all webhook dispatch attempts in `WebhookDeliveryRecord` with `delivery_id`, `job_id`, `event_type`, `url`, `status` (`pending`, `delivered`, `failed`, `exhausted`), `attempts`, `max_retries`, `last_status_code`, `last_error`, `payload`, `created_at`, `updated_at`.
   - Thread-safe storage with methods: `get_delivery`, `list_deliveries`, `count_deliveries`, `delete_delivery`, and `clear_deliveries`.

2. **Dead-Letter Queue (DLQ) & Redrive Mechanism**:
   - When HTTP status code 4xx (non-retryable client error) is returned, the delivery marks `status = 'failed'`.
   - When retries are exhausted on 5xx errors or network exceptions, status transitions to `'exhausted'` (dead-letter queue).
   - Added `redrive_delivery` on `WebhookDispatcher` supporting optional secret overrides and updated payload dispatch.

3. **REST API Endpoints (`src/api/routes/webhooks.py`)**:
   - `GET /api/v1/webhooks/deliveries`: Query past deliveries with status, job_id, limit, offset filtering.
   - `GET /api/v1/webhooks/deliveries/{delivery_id}`: Retrieve specific delivery record.
   - `GET /api/v1/webhooks/dlq`: Dedicated DLQ inspection endpoint returning all exhausted deliveries.
   - `POST /api/v1/webhooks/deliveries/{delivery_id}/redrive`: Redrive failed or dead-lettered delivery.
   - `POST /api/v1/webhooks/dlq/{delivery_id}/redrive`: DLQ redrive alias endpoint.
   - `DELETE /api/v1/webhooks/deliveries/{delivery_id}`: Remove specific delivery record from ledger.
   - `DELETE /api/v1/webhooks/deliveries`: Clear delivery audit ledger.

---

## 2. Verification Evidence

### Test Suite Results
- **Targeted Test Suite (`tests/test_webhook_dlq_and_ledger.py`)**:
  - `test_delivery_record_creation_on_dispatch_success`: PASSED
  - `test_delivery_record_creation_on_dispatch_400_aborts_to_failed`: PASSED
  - `test_delivery_record_retries_and_dead_letter_exhaustion`: PASSED
  - `test_list_deliveries_filter_by_job_id_and_status`: PASSED
  - `test_delete_delivery_and_clear`: PASSED
  - `test_redrive_exhausted_delivery_success`: PASSED
  - `test_redrive_nonexistent_delivery_returns_none`: PASSED
  - `test_redrive_with_secret_override_verifies_signature`: PASSED
  - `test_api_list_deliveries_empty`: PASSED
  - `test_api_list_deliveries_with_data_and_pagination`: PASSED
  - `test_api_get_delivery_details`: PASSED
  - `test_api_get_delivery_not_found`: PASSED
  - `test_api_dlq_endpoint`: PASSED
  - `test_api_redrive_endpoints`: PASSED
  - `test_api_delete_delivery_and_clear_all`: PASSED
  - **15/15 PASSED in 18.45s**
  - **39/39 across all webhook suites passed**

### Statement Coverage
```
Name                         Stmts   Miss  Cover   Missing
----------------------------------------------------------
src\api\routes\webhooks.py      48      0   100%
src\api\webhooks.py            143      7    95%
----------------------------------------------------------
TOTAL                          191      7    96%
```
- Module statement coverage: **96%** (exceeds the 60% requirement).
