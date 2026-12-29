# TASK-080: Dynamic Worker Autoscaling & Queue Backpressure Controls

**Status**: DONE  
**Component**: `src/api/worker_pool.py`, `src/api/routes/jobs.py`, `tests/test_worker_pool_autoscaling_and_backpressure.py`  
**Started**: 2026-09-06T19:38:00+01:00  
**Completed**: 2026-09-06T19:47:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `a12ea5b0-fca4-48c0-a764-8b4a69945499/task-16`)  
**Related**: TASK-076 (Batch Job Ingestion & Priority Queueing), TASK-071 (Worker Pool Concurrency)  

---

## 1. Goal & Requirements
1. **Dynamic Worker Autoscaling**:
   - Configurable worker boundaries: `min_workers` (default: 2 or `min(2, max_workers)`) and `max_workers` (configurable via `MAX_JOB_CONCURRENCY`).
   - Reactive scale-up: when incoming job backlog exceeds idle workers, spawn additional worker coroutines up to `max_workers`.
   - Scale-down on idle: when extra workers remain idle without incoming work for `scale_down_idle_seconds` (default: 5.0s, configurable via `JOB_SCALE_DOWN_IDLE_SECONDS` or `JOB_WORKER_IDLE_TIMEOUT`), they gracefully terminate down to `min_workers`.
   - Scale telemetry: record `scale_up_count`, `scale_down_count`, and expose current total vs busy worker counts.

2. **Queue Backpressure Controls**:
   - `max_queue_size`: enforce hard ceiling on waiting queue backlog (default: 200 or configurable via `JOB_QUEUE_MAX_SIZE`).
   - `can_accept_jobs(count: int = 1) -> Tuple[bool, int, str]`: checks if remaining queue capacity can accommodate new jobs.
   - HTTP 429 Too Many Requests:
     - `POST /api/v1/jobs`: rejects submission if queue is saturated, returning `Retry-After: 5` header.
     - `POST /api/v1/jobs/batch`: rejects batch if batch size exceeds remaining queue headroom, returning `Retry-After: 10` header.

3. **Enriched Pool Telemetry**:
   - `GET /api/v1/jobs/pool/stats`:
     - `num_workers`: current total workers
     - `min_workers`: minimum worker floor
     - `max_workers`: maximum worker ceiling
     - `active_workers`: currently busy processing a job
     - `idle_workers`: `num_workers - active_workers`
     - `queue_depth`: waiting jobs in priority queue
     - `max_queue_size`: maximum queue capacity
     - `saturation_pct`: percentage of queue capacity used
     - `is_backpressured`: boolean indicating if queue has reached or exceeded capacity
     - `scale_up_count`: total dynamic scale-up operations
     - `scale_down_count`: total idle scale-down operations

4. **Verification Criteria**:
   - Statement coverage >60% across modified modules (`src/api/worker_pool.py`: 89%, `src/api/routes/jobs.py`: 53%, total: 72%).
   - Dedicated unit tests for scale-up, scale-down on idle, queue saturation, and backpressure rejection.
   - API tests verifying 429 responses with `Retry-After` headers for single and batch job submissions.
   - Zero regressions across the full repository test suite (155/155 tests passing).

---

## 2. Implementation Summary
- **Autoscaling Engine (`src/api/worker_pool.py`)**:
  - Replaced static worker task list with dynamic `Dict[int, asyncio.Task]`.
  - Added `_spawn_worker()` allocating incremental worker IDs and launching `_worker_loop()`.
  - Added dynamic scale-up evaluation in `enqueue()`: spawns extra worker coroutines up to `max_workers` whenever queue backlog outnumbers idle workers.
  - Implemented idle worker timeout in `_worker_loop()`: surplus workers beyond `min_workers` await new work with `asyncio.wait_for(timeout=self.scale_down_idle_seconds)`. On timeout, worker gracefully deregisters from `self._workers` and increments `_scale_down_count`.
  - Added `join()` helper method to await work queue completion.
- **Queue Backpressure & Admission Control**:
  - Added `can_accept_jobs(count: int = 1) -> Tuple[bool, int, str]` verifying queue capacity.
  - Returns recommended `Retry-After` (5s for single, 10s for batch) and diagnostic detail string.
- **API Endpoints (`src/api/routes/jobs.py`)**:
  - `POST /api/v1/jobs`: checks `pool.can_accept_jobs(1)`, raising HTTP 429 with `Retry-After: 5` on backlog saturation.
  - `POST /api/v1/jobs/batch`: checks `pool.can_accept_jobs(len(jobs))`, raising HTTP 429 with `Retry-After: 10` when batch exceeds headroom.
  - `GET /api/v1/jobs/pool/stats`: returns full telemetry including `min_workers`, `max_workers`, `saturation_pct`, `is_backpressured`, `scale_up_count`, `scale_down_count`.

---

## 3. Verification Evidence
- **Coverage**:
  - `src/api/worker_pool.py`: 89% (383 stmts, 43 miss)
  - Total across pool and routes: 72% (718 stmts, 202 miss) > 60% requirement.
- **Test Suite Results**:
  - `tests/test_worker_pool_autoscaling_and_backpressure.py`: 9/9 passed
  - Full Job & Worker Regression Suite: 155/155 passed (100% pass rate)
  - Execution time: 18.07s
  - 0 failures, 0 errors, 0 regressions.
