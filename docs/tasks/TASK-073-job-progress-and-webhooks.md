# TASK-073: Real-Time Job Progress Tracking, Event Streaming & Webhook Dispatch for Background SEO/GEO Jobs

**Status**: DONE  
**Component**: `src/api/schemas.py`, `src/api/webhooks.py`, `src/api/job_store.py`, `src/api/routes/jobs.py`, `src/api/worker_pool.py`, `tests/test_job_progress_and_webhooks.py`  
**Started**: 2026-09-06T18:15:00+01:00  
**Completed**: 2026-09-06T19:20:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-072 (Job Cancellation, Timeout & Retries), TASK-071 (Worker Pool), TASK-070 (Job Store)  

---

## 1. Goal & Requirements
1. **Schema Extensions (`src/api/schemas.py`)**:
   - `JobProgress`: tracks `progress_pct` (0.0 to 100.0), `current_phase` (0 to 9), `phase_name`, `completed_phases`, `total_phases`, `completed_fields`, `total_fields`, `message`, and `updated_at` (with default factory).
   - `JobEvent`: tracks `event_id`, `job_id`, `event_type`, `timestamp` (with default factory), `message`, and structured `data`.
   - `WebhookConfig`: client webhook subscription containing `url`, optional `secret` (HMAC SHA-256), `events` list (default `["*"]`), `max_retries`, and `timeout_seconds`.
   - Embed `webhook: Optional[WebhookConfig] = None` in `JobSubmitRequest`.
   - Embed `progress: Optional[JobProgress] = None` and `events: Optional[List[JobEvent]] = None` in `JobResponse`.

2. **Webhook Dispatcher (`src/api/webhooks.py`)**:
   - `WebhookDispatcher`: asynchronous dispatcher using `httpx.AsyncClient`.
   - HMAC SHA-256 signature calculation in header `X-SEO-Signature: sha256=<hex>` when secret is provided.
   - Standard delivery headers: `X-SEO-Event`, `X-SEO-Delivery`, `Content-Type: application/json`.
   - Event filter matching (wildcard `*` vs specific event types e.g. `job.completed`, `job.failed`, `job.cancelled`).
   - Abort retries on non-429 client errors (400-499 status codes), adhering to webhook industry standards (Stripe/GitHub style).
   - Support `data` and `payload` kwargs aliases, and `webhook` and `config` kwargs aliases for seamless caller interoperability.
   - Exponential backoff retry on network timeouts or HTTP 5xx responses.

3. **Store Event Tracking (`src/api/job_store.py`)**:
   - Extend `BaseJobStore` with `add_event(job_id, event)` and `get_events(job_id) -> List[JobEvent]`.
   - Implement event logging in both `InMemoryJobStore` and `SQLiteJobStore`.
   - Cascading event deletion when job is deleted or store is cleared.

4. **API Endpoints & Orchestrator Integration (`src/api/routes/jobs.py` & `src/api/worker_pool.py`)**:
   - `GET /api/v1/jobs/{job_id}/progress`: returns granular `JobProgress`.
   - `GET /api/v1/jobs/{job_id}/events`: returns list of chronological `JobEvent`s.
   - Dynamic store resolution in `JobWorkerPool` to prevent singleton desynchronization.
   - Event recording and webhook triggering on job creation, start, phase completion, final completion, cancellation, and failure.

5. **Verification & Quality Gate**:
   - Comprehensive test suite `tests/test_job_progress_and_webhooks.py` (23 unit and integration tests passing).
   - Coverage gate: 88% overall statement coverage across modified modules (`webhooks.py` 95%, `job_store.py` 88%, `worker_pool.py` 90%, `routes/jobs.py` 82%).
   - Full 12-suite regression test suite: 143 passed in 42.23s with zero failures.

---

## 2. Verification Evidence

### Statement Coverage Gate:
```
---------- coverage: platform win32, python 3.12.10-final-0 ----------
Name                     Stmts   Miss  Cover
--------------------------------------------
src\api\job_store.py       254     30    88%
src\api\routes\jobs.py     206     38    82%
src\api\webhooks.py         78      4    95%
src\api\worker_pool.py     222     22    90%
--------------------------------------------
TOTAL                      760     94    88%
```
Requirement: >60% coverage on changed lines.  
Actual: 88% overall coverage (exceeds requirement by 28 percentage points).

### Regression Suite Verification:
```
======================= 143 passed, 1 warning in 42.23s =======================
```
All 12 test suites passed:
- `tests/test_job_progress_and_webhooks.py` (23 passed)
- `tests/test_worker_pool.py` (18 passed)
- `tests/test_worker_pool_resilience.py` (10 passed)
- `tests/test_job_store.py` (10 passed)
- `tests/test_api_jobs.py` (8 passed)
- `tests/test_api_integration.py` (4 passed)
- `tests/test_api_health.py` (4 passed)
- `tests/test_api_automation.py` (14 passed)
- `tests/test_master_registry.py` (12 passed)
- `tests/test_automation_cache.py` (9 passed)
- `tests/test_cli.py` (13 passed)
- `tests/test_orchestrator_automation.py` (18 passed)
