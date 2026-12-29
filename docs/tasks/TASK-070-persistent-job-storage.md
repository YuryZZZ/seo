# TASK-070: Persistent Background Job Storage & Pluggable Store Architecture

**Status**: DONE  
**Component**: `src/api/job_store.py`, `src/api/routes/jobs.py`, `tests/test_job_store.py`, `tests/test_api_jobs.py`, `tests/test_api_integration.py`  
**Started**: 2026-09-06T17:09:00+01:00  
**Completed**: 2026-09-06T17:13:30+01:00  
**Schedule**: `0 * * * *` (Hourly standing daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-067 (API Automation Routes), TASK-069 (Automation Result Caching and Job Result Enrichment)  

---

## 1. Goal & Requirements
1. **Pluggable Job Store Interface (`src/api/job_store.py`)**:
   - Define `BaseJobStore` abstract base class supporting CRUD, listing with pagination and status filtering, counting, and clearing.
   - Implement `InMemoryJobStore` with thread-safe operations and dict-like compatibility for seamless backward compatibility with existing tests and fixtures (`_jobs_store`).
   - Implement `SQLiteJobStore` using Python's standard `sqlite3` for durable persistent storage across process restarts without adding external third-party dependencies.
   - Provide store factory `get_job_store()` and `set_job_store()` supporting environment-based switching via `JOB_STORE_TYPE` (`memory`, `sqlite`).
2. **Integration with Job Routes (`src/api/routes/jobs.py`)**:
   - Decouple raw dictionary operations from API routes by utilizing `job_store`.
   - Maintain `_jobs_store` and `_jobs_lock` for 100% backward compatibility with existing tests.
   - Support optional `status` query filtering in `GET /api/v1/jobs`.
3. **Comprehensive Unit & Integration Test Suite (`tests/test_job_store.py`)**:
   - Test CRUD operations on `InMemoryJobStore`.
   - Test CRUD operations and durability on `SQLiteJobStore` (including database reload from disk).
   - Test filtering, pagination, missing item handling, and invalid arguments.
   - Test dict-compatibility methods (`__getitem__`, `__setitem__`, `__delitem__`, `__contains__`, `get`, `values`, `clear`).
   - Verify that all existing API job tests in `tests/test_api_jobs.py` and `tests/test_api_integration.py` pass without regression.

---

## 2. Implementation Summary
1. **Created `src/api/job_store.py`**:
   - `BaseJobStore` abstract base class with full dict mapping support (`__getitem__`, `__setitem__`, `__delitem__`, `__contains__`, `__len__`, `get`, `values`, `clear`).
   - `_normalize_dt()` and `_coerce_uuid()` utilities for clean UTC datetime coercion and UUID string normalization.
   - `InMemoryJobStore` backed by `threading.RLock()` and safe datetime sorting.
   - `SQLiteJobStore` using standard `sqlite3` with indexed `status` and `created_at` columns, JSON schema validation via `JobResponse.model_validate_json()`, persistent single-connection handling, context manager support, and explicit `close()` to release OS locks on Windows.
   - Global singleton factory functions `get_job_store(store_type, db_path)` and `set_job_store(store)`.
2. **Integrated with `src/api/routes/jobs.py`**:
   - Replaced raw dictionary mutations with `job_store.add()`, `job_store.get()`, `job_store.update()`, `job_store.delete()`, and `job_store.list(limit, offset, status)`.
   - Aliased `_jobs_store = job_store` for 100% backwards compatibility with legacy tests.
   - Added optional `status: Optional[str] = Query(None)` to `GET /api/v1/jobs` for server-side status filtering.
3. **Created `tests/test_job_store.py`**:
   - 12 comprehensive unit and integration tests covering UUID coercion, `InMemoryJobStore` CRUD/pagination/filtering, `SQLiteJobStore` durability across instances, dict compatibility, and factory switching.

---

## 3. Verification Evidence
- **Job Store Unit Tests**:
  - `pytest tests/test_job_store.py -v`: 12/12 passed in 1.71s
- **Job API Endpoints & Integration Tests**:
  - `pytest tests/test_api_jobs.py tests/test_api_integration.py -v`: 12/12 passed in 6.72s
- **Code Coverage**:
  - `pytest tests/test_job_store.py tests/test_api_jobs.py tests/test_api_integration.py --cov=src.api.job_store --cov=src.api.routes.jobs`:
    - `src/api/job_store.py`: **88% coverage**
    - `src/api/routes/jobs.py`: **69% coverage**
    - **Total Combined Coverage: 82%** (comfortably exceeding >60% gate)
- **Full Regression Test Suite**:
  - `pytest tests/test_job_store.py tests/test_api_jobs.py tests/test_api_integration.py tests/test_api_health.py tests/test_api_automation.py tests/test_master_registry.py tests/test_automation_cache.py tests/test_orchestrator_automation.py`:
  - **78/78 tests passed** in 58.51s with zero regressions.
