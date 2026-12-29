# TASK-072: Job Cancellation, Timeout Protection, and Retry Mechanics for Background SEO/GEO Jobs

**Status**: DONE  
**Component**: `src/api/worker_pool.py`, `src/api/routes/jobs.py`, `tests/test_worker_pool.py`  
**Started**: 2026-09-06T18:00:00+01:00  
**Completed**: 2026-09-06T18:10:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `a12ea5b0-fca4-48c0-a764-8b4a69945499/task-16`)  
**Related**: TASK-071 (Job Worker Pool & Concurrency Throttling), TASK-070 (Persistent Job Store Architecture)  

---

## 1. Goal & Requirements
1. **Cancellation Protocol (`cancel_job`)**:
   - Implemented `cancel_job(job_id: UUID) -> bool` on `JobWorkerPool`.
   - Supports cancelling jobs in `pending` (queued in `asyncio.Queue` prior to worker dequeue), `running` (currently active in worker loop), and `retrying` states.
   - For currently running jobs, cancels the dedicated subtask without cancelling or disrupting the parent worker consumer loop.
   - Updates job record in `BaseJobStore` to status `"cancelled"` with timestamp and `"Job cancelled by user"`.
   - Protects terminal states: rejects cancellation with `False` (or HTTP 400 in API) if job is already `"completed"`, `"failed"`, or `"cancelled"`.
   - Increments pool metric `total_cancelled`.
2. **Timeout Protection (`job_timeout`)**:
   - Enforces per-job timeout limits configured via `job_timeout` parameter or `JOB_TIMEOUT_SECONDS` (default: 300.0s).
   - Wraps runner execution inside `asyncio.wait_for`.
   - When timeout expires, catches `asyncio.TimeoutError` and safely marks job `"failed"` with explicit error message (`"Job timed out after X seconds"`), or initiates retry logic if retries remain and `retry_on_timeout` is enabled.
3. **Automatic Retry Mechanics & Backoff**:
   - Extended worker pool with `max_retries` (env `MAX_JOB_RETRIES`), `retry_delay` (env `JOB_RETRY_DELAY_SECONDS`), and `retry_on_timeout` (env `RETRY_ON_TIMEOUT`).
   - On transient failure or timeout (when `retries < max_retries`), transitions job to `"retrying"`, increments `job.retry_count`, awaits backoff delay, and re-enqueues `(job_id, request)`.
   - When max retries are exhausted, transitions job to `"failed"` with detailed diagnostic error message.
4. **API Route Endpoints & Lifecycle Guards (`src/api/routes/jobs.py`)**:
   - `POST /api/v1/jobs/{job_id}/cancel`: Returns 200 on successful cancellation, 404 on nonexistent job, and 400 Bad Request on terminal states.
   - Added cancellation guards in `run_orchestrator_job`:
     - Checks at entry: skips execution if job was pre-cancelled.
     - Checks before completion write: prevents overwriting `"cancelled"` with `"completed"`.
     - Checks in error handler: prevents overwriting `"cancelled"` with `"failed"`.
5. **Architectural Resilience & Bug Fixes**:
   - Avoided Python `bool(store)` falsy evaluation on empty stores (`__len__() == 0`) by using `store if store is not None else get_job_store()`.
   - Decoupled worker consumer task from running job execution by spawning an isolated subtask `asyncio.create_task(...)` for each job. Cancelling a job cancels only the execution subtask, preserving the worker pool's queue consumer integrity.

---

## 2. Verification Evidence
- **Targeted Test Execution**:
  - `pytest tests/test_worker_pool.py -v`: **17/17 passed** in 4.87s.
  - Verification includes:
    - Default and env initialization.
    - Start/stop idempotency and rejection when stopped.
    - Concurrency throttling (max_workers=2 with 6 jobs).
    - Error handling resilience.
    - Pool stats endpoint structure and active enqueue.
    - Job timeout without retry (immediate failure transition).
    - Job timeout with retry and eventual success.
    - Job retry on exception and max retry exhaustion.
    - Cancellation of queued job before worker dequeues.
    - Cancellation of running job via subtask cancellation.
    - Terminal state rejection (returns False / HTTP 400).
    - API cancel endpoint success, 400 terminal state error, and 404 not found.
- **Coverage Gate**:
  - `src/api/worker_pool.py`: **98%** statement coverage (157/160 statements).
  - `src/api/routes/jobs.py`: **68%** statement coverage (75/111 statements).
  - Combined coverage: **86%** (exceeds >60% requirement).
- **Full Regression Test Suite**:
  - `pytest tests/test_worker_pool.py tests/test_job_store.py tests/test_api_jobs.py tests/test_api_integration.py tests/test_api_health.py tests/test_api_automation.py tests/test_master_registry.py tests/test_automation_cache.py tests/test_cli.py tests/test_orchestrator_automation.py -v`:
  - **109/109 tests passed** in 39.54s with 0 failures and 0 regressions.
