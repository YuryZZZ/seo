# TASK-071: Asynchronous Worker Pool & Concurrency Limiting for Background SEO/GEO Jobs

**Status**: DONE  
**Component**: `src/api/worker_pool.py`, `src/api/routes/jobs.py`, `src/api/main.py`, `tests/test_worker_pool.py`  
**Started**: 2026-09-06T17:15:00+01:00  
**Completed**: 2026-09-06T17:20:00+01:00  
**Schedule**: `0 * * * *` (Hourly standing daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-070 (Persistent Background Job Storage), TASK-069 (Automation Result Caching)  

---

## 1. Goal & Requirements
1. **Asynchronous Job Worker Pool (`src/api/worker_pool.py`)**:
   - Created `JobWorkerPool` managing an `asyncio.Queue` and configurable number of concurrent worker tasks (`max_workers`).
   - Configurable via constructor parameter and environment variable `MAX_JOB_CONCURRENCY` (default: 2).
   - Implemented `start()`, `stop(timeout=5.0)`, and `enqueue(job_id, request)`.
   - Built real-time metric tracking: `active_workers`, `queued_jobs`, `max_workers`, `total_processed`, `total_failed`, `is_running`.
   - Provided global accessors `get_worker_pool()` and `set_worker_pool()`.
2. **Integration with Job Routes (`src/api/routes/jobs.py`)**:
   - If worker pool is running, jobs are enqueued to the pool for rate-limited background processing.
   - If worker pool is not running (e.g. lightweight isolated tests), transparently falls back to FastAPI `BackgroundTasks` for 100% backward compatibility.
   - Added `GET /api/v1/jobs/pool/stats` endpoint returning real-time queue and worker utilization metrics.
3. **Application Lifespan Integration (`src/api/main.py`)**:
   - Supported graceful shutdown and startup via FastAPI lifespan context manager with optional `AUTO_START_WORKER_POOL` env var.
4. **Comprehensive Unit & Integration Test Suite (`tests/test_worker_pool.py`)**:
   - 8/8 unit and integration tests passing.
   - Concurrency limit verification confirmed: 6 submitted jobs with `max_workers=2` executed with maximum observed concurrency of exactly 2.
   - Error resilience confirmed: worker pool catches exceptions, increments `total_failed`, and continues draining queue.
   - 100/100 tests passing in full regression test suite.

---

## 2. Verification Evidence
- **Targeted Test Execution**:
  - `pytest tests/test_worker_pool.py -v`: 8/8 passed in 4.04s.
- **Coverage Gate**:
  - `src/api/worker_pool.py`: **97%** statement coverage.
  - `src/api/job_store.py`: **88%** statement coverage.
  - `src/api/routes/jobs.py`: **71%** statement coverage.
  - Total combined coverage: **85%** (exceeds >60% requirement).
- **Full Regression Test Suite**:
  - `pytest tests/test_worker_pool.py tests/test_job_store.py tests/test_api_jobs.py tests/test_api_integration.py tests/test_api_health.py tests/test_api_automation.py tests/test_master_registry.py tests/test_automation_cache.py tests/test_cli.py tests/test_orchestrator_automation.py`:
  - **100/100 tests passed** in 45.90s with 0 failures and 0 regressions.
