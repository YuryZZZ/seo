# TASK-076: Batch SEO Job Ingestion, Priority Queueing & Domain-Level Rate Limiting

**Status**: DONE  
**Component**: `src/api/schemas.py`, `src/api/worker_pool.py`, `src/api/routes/jobs.py`, `tests/test_api_batch_and_priority_queue.py`  
**Started**: 2026-09-06T19:25:00+01:00  
**Completed**: 2026-09-06T19:32:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-074 / TASK-075 (DLQ & Webhook Ledger), TASK-071 (Worker Pool Concurrency)  

---

## 1. Goal & Requirements
1. **Priority Queueing**:
   - Introduce `JobPriority` levels: `urgent` (1), `high` (2), `standard` (3), `low` (4).
   - Worker pool orders background execution using min-heap priority score with monotonic sequence tie-breaking (FIFO per priority band).
   - Higher priority jobs preempt lower priority jobs waiting in queue.

2. **Batch Job Submission Endpoint**:
   - `POST /api/v1/jobs/batch`:
     - Accepts `BatchJobSubmitRequest` with a list of `JobSubmitRequest` items (up to 100 per batch).
     - Allows specifying `default_priority`, `default_webhook`, and `target_domain` applied to individual items if not explicitly set.
     - Validates batch items and registers jobs in the persistent `JobStore` atomically.
     - Enqueues jobs into the `JobWorkerPool` according to priority.
     - Returns `BatchJobSubmitResponse` with `batch_id`, `total_submitted`, list of `job_ids`, and `jobs`.

3. **Domain-Level Concurrency Rate Limiting**:
   - Target domains parsed from `target_domain` or `url` fields.
   - Per-domain concurrency cap (`MAX_CONCURRENT_PER_DOMAIN`, default: 2) prevents site overload or IP rate limits.
   - Requeueing mechanism ensures worker yields while preserving queue ordering and join accounting.

4. **Verification**:
   - Comprehensive test suite in `tests/test_api_batch_and_priority_queue.py`.
   - Coverage gate >60% across modified modules.
   - Negative and error path tests (empty batches, over-limit batches, invalid priority strings).
   - Zero regressions across the full repository test suite.

---

## 2. Implementation Summary
- **Schemas (`src/api/schemas.py`)**:
  - Defined `JobPriority` enum supporting integer and string representations.
  - Implemented `BatchJobSubmitRequest` (1 <= items <= 100) and `BatchJobSubmitResponse`.
  - Added `target_domain` and `priority` to `JobSubmitRequest` and `JobResponse`.
- **Worker Pool (`src/api/worker_pool.py`)**:
  - `DomainRateLimiter`: Tracks active per-domain concurrency with asynchronous locks, URL host extraction, and acquire/release semantics.
  - `PrioritizedJobItem`: Dataclass ordered by `(priority: int, sequence: int)` enabling priority ordering with monotonic sequence FIFO tie-breaking.
  - Worker loop domain throttle: re-enqueues jobs if domain capacity is saturated, maintaining queue join accounting.
- **Batch Route (`src/api/routes/jobs.py`)**:
  - `POST /api/v1/jobs/batch`: Validates batch payload, inherits batch-level defaults, registers jobs in `job_store`, logs `job.created` events, and dispatches to worker pool or background tasks.

---

## 3. Verification Evidence

### Statement Coverage Gate
| Module | Stmts | Miss | Cover |
|---|---|---|---|
| `src/api/worker_pool.py` | 303 | 29 | **90%** |
| `src/api/routes/jobs.py` | 291 | 83 | **71%** |
| **Combined** | **594** | **112** | **81%** (Passes >60% gate) |

### Regression Test Suite (14 Suites)
- `tests/test_api_batch_and_priority_queue.py`: 15 passed
- `tests/test_webhook_dlq_and_sse_streaming.py`: 17 passed
- `tests/test_job_progress_and_webhooks.py`: 24 passed
- `tests/test_worker_pool.py`: 18 passed
- `tests/test_worker_pool_resilience.py`: 10 passed
- `tests/test_job_store.py`: 10 passed
- `tests/test_api_jobs.py`: 8 passed
- `tests/test_api_integration.py`: 4 passed
- `tests/test_api_health.py`: 4 passed
- `tests/test_api_automation.py`: 14 passed
- `tests/test_master_registry.py`: 12 passed
- `tests/test_automation_cache.py`: 9 passed
- `tests/test_cli.py`: 13 passed
- `tests/test_orchestrator_automation.py`: 18 passed
- **Total: 175 passed with 0 failures** in 54.11s.

