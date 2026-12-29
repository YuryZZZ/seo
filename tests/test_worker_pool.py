"""
Unit and integration tests for JobWorkerPool and concurrency limiting.
"""

import asyncio
from datetime import datetime, timezone
import pytest
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.job_store import InMemoryJobStore, get_job_store
from src.api.main import app
from src.api.schemas import JobSubmitRequest, JobResponse
from src.api.worker_pool import (
    JobWorkerPool,
    get_worker_pool,
    set_worker_pool,
)


@pytest.fixture(autouse=True)
def reset_global_worker_pool():
    """Ensure global worker pool is cleanly reset before and after each test."""
    original_pool = get_worker_pool()
    yield
    if original_pool and original_pool.is_running:
        asyncio.run(original_pool.stop(timeout=1.0))
    set_worker_pool(None)


@pytest.mark.asyncio
class TestJobWorkerPoolCore:
    async def test_initialization_defaults_and_env(self, monkeypatch):
        # Default
        pool = JobWorkerPool(max_workers=None)
        assert pool.max_workers == 2
        assert pool.is_running is False
        assert pool.get_metrics()["active_workers"] == 0
        assert pool.get_metrics()["queued_jobs"] == 0

        # Custom max_workers
        pool3 = JobWorkerPool(max_workers=5)
        assert pool3.max_workers == 5

        # Env variable override
        monkeypatch.setenv("MAX_JOB_CONCURRENCY", "4")
        pool_env = JobWorkerPool()
        assert pool_env.max_workers == 4

        # Non-numeric env fallback
        monkeypatch.setenv("MAX_JOB_CONCURRENCY", "invalid")
        pool_fallback = JobWorkerPool()
        assert pool_fallback.max_workers == 2

    async def test_start_and_stop_idempotent(self):
        pool = JobWorkerPool(max_workers=2)
        assert pool.is_running is False

        await pool.start()
        assert pool.is_running is True
        assert len(pool._workers) == 2

        # Idempotent start
        await pool.start()
        assert len(pool._workers) == 2

        await pool.stop()
        assert pool.is_running is False

        # Idempotent stop
        await pool.stop()
        assert pool.is_running is False

    async def test_enqueue_rejected_when_stopped(self):
        pool = JobWorkerPool(max_workers=2)
        job_id = uuid4()
        req = JobSubmitRequest(topic="Valid Test Topic", keywords=["k1"], content_type="blog")
        
        result = await pool.enqueue(job_id, req)
        assert result is False
        assert pool.get_metrics()["queued_jobs"] == 0

    async def test_successful_job_execution(self):
        processed_jobs = []

        async def mock_runner(job_id, request):
            await asyncio.sleep(0.01)
            processed_jobs.append((job_id, request.topic))

        pool = JobWorkerPool(max_workers=2, runner=mock_runner)
        await pool.start()

        req1 = JobSubmitRequest(topic="Topic 1 Long", keywords=["k1"], content_type="blog")
        req2 = JobSubmitRequest(topic="Topic 2 Long", keywords=["k2"], content_type="blog")
        id1, id2 = uuid4(), uuid4()

        assert await pool.enqueue(id1, req1) is True
        assert await pool.enqueue(id2, req2) is True

        # Wait for queue to drain
        await pool._queue.join()
        await pool.stop()

        assert len(processed_jobs) == 2
        assert (id1, "Topic 1 Long") in processed_jobs
        assert (id2, "Topic 2 Long") in processed_jobs
        metrics = pool.get_metrics()
        assert metrics["total_processed"] == 2
        assert metrics["total_failed"] == 0

    async def test_concurrency_limit_enforced(self):
        max_concurrency_observed = 0
        current_concurrency = 0
        lock = asyncio.Lock()

        async def slow_runner(job_id, request):
            nonlocal current_concurrency, max_concurrency_observed
            async with lock:
                current_concurrency += 1
                if current_concurrency > max_concurrency_observed:
                    max_concurrency_observed = current_concurrency

            await asyncio.sleep(0.04)

            async with lock:
                current_concurrency -= 1

        # Strict concurrency limit of 2 with 6 jobs
        pool = JobWorkerPool(max_workers=2, runner=slow_runner)
        await pool.start()

        for i in range(6):
            req = JobSubmitRequest(topic=f"Concurrent Topic {i}", keywords=["test"], content_type="blog")
            await pool.enqueue(uuid4(), req)

        await pool._queue.join()
        await pool.stop()

        assert max_concurrency_observed == 2
        assert pool.get_metrics()["total_processed"] == 6

    async def test_error_handling_resilience(self):
        call_count = 0

        async def failing_runner(job_id, request):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("Simulated failure on first job")
            await asyncio.sleep(0.01)

        pool = JobWorkerPool(max_workers=1, runner=failing_runner)
        await pool.start()

        await pool.enqueue(uuid4(), JobSubmitRequest(topic="Job 1 Topic", keywords=["k1"], content_type="blog"))
        await pool.enqueue(uuid4(), JobSubmitRequest(topic="Job 2 Topic", keywords=["k2"], content_type="blog"))

        await pool._queue.join()
        await pool.stop()

        metrics = pool.get_metrics()
        assert metrics["total_processed"] == 1
        assert metrics["total_failed"] == 1
        assert call_count == 2


class TestJobWorkerPoolEndpoints:
    def test_pool_stats_endpoint_structure(self):
        client = TestClient(app)
        response = client.get("/api/v1/jobs/pool/stats")
        assert response.status_code == 200
        data = response.json()
        assert "is_running" in data
        assert "max_workers" in data
        assert "active_workers" in data
        assert "queued_jobs" in data
        assert "total_processed" in data
        assert "total_failed" in data

    @pytest.mark.asyncio
    async def test_create_job_enqueues_to_active_pool(self):
        processed = []

        async def tracking_runner(job_id, request):
            processed.append(job_id)

        custom_pool = JobWorkerPool(max_workers=1, runner=tracking_runner)
        await custom_pool.start()
        set_worker_pool(custom_pool)

        client = TestClient(app)
        response = client.post(
            "/api/v1/jobs",
            json={"topic": "Pool Enqueue Test", "keywords": ["worker", "test"], "content_type": "blog"}
        )
        assert response.status_code == 201
        created_job_id = response.json()["job_id"]

        await custom_pool._queue.join()
        await custom_pool.stop()

        assert str(processed[0]) == created_job_id


@pytest.mark.asyncio
class TestJobWorkerPoolTimeoutsAndRetries:
    async def test_job_timeout_without_retry(self):
        store = InMemoryJobStore()

        async def slow_runner(job_id, request):
            await asyncio.sleep(0.3)

        pool = JobWorkerPool(
            max_workers=1,
            job_timeout=0.05,
            max_retries=0,
            runner=slow_runner,
            store=store,
        )
        await pool.start()

        job_id = uuid4()
        req = JobSubmitRequest(topic="Timeout Topic Test", keywords=["timeout"], content_type="blog")
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)

        assert await pool.enqueue(job_id, req) is True
        await pool._queue.join()
        await pool.stop()

        final_job = store.get(job_id)
        assert final_job is not None
        assert final_job.status == "failed"
        assert "timed out after" in (final_job.error_message or "")
        assert final_job.completed_at is not None

        metrics = pool.get_metrics()
        assert metrics["total_failed"] == 1
        assert metrics["total_processed"] == 0

    async def test_job_timeout_with_retry_eventual_success(self):
        store = InMemoryJobStore()
        attempts = 0

        async def sometimes_slow_runner(job_id, request):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                await asyncio.sleep(0.3)
            else:
                await asyncio.sleep(0.01)

        pool = JobWorkerPool(
            max_workers=1,
            job_timeout=0.05,
            max_retries=2,
            retry_on_timeout=True,
            retry_delay=0.01,
            runner=sometimes_slow_runner,
            store=store,
        )
        await pool.start()

        job_id = uuid4()
        req = JobSubmitRequest(topic="Timeout Retry Topic", keywords=["retry"], content_type="blog")
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)

        assert await pool.enqueue(job_id, req) is True
        await pool._queue.join()
        await pool.stop()

        assert attempts == 2
        metrics = pool.get_metrics()
        assert metrics["total_retried"] == 1
        assert metrics["total_processed"] == 1
        assert metrics["total_failed"] == 0

    async def test_job_retry_on_exception_and_exhaustion(self):
        store = InMemoryJobStore()
        attempts = 0

        async def failing_runner(job_id, request):
            nonlocal attempts
            attempts += 1
            raise ValueError(f"Crash on attempt {attempts}")

        pool = JobWorkerPool(
            max_workers=1,
            max_retries=2,
            retry_delay=0.01,
            runner=failing_runner,
            store=store,
        )
        await pool.start()

        job_id = uuid4()
        req = JobSubmitRequest(topic="Exhaustion Test", keywords=["exhaust"], content_type="blog")
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)

        await pool.enqueue(job_id, req)
        await pool._queue.join()
        await pool.stop()

        assert attempts == 3  # 1 initial + 2 retries
        final_job = store.get(job_id)
        assert final_job is not None
        assert final_job.status == "failed"
        assert "Crash on attempt 3" in (final_job.error_message or "")
        assert final_job.retry_count == 2

        metrics = pool.get_metrics()
        assert metrics["total_retried"] == 2
        assert metrics["total_failed"] == 1


@pytest.mark.asyncio
class TestJobWorkerPoolCancellation:
    async def test_cancel_queued_job_before_worker_picks_it_up(self):
        store = InMemoryJobStore()
        started_event = asyncio.Event()
        release_event = asyncio.Event()
        second_job_ran = False

        async def blocker_runner(job_id, request):
            nonlocal second_job_ran
            if request.topic == "First Job":
                started_event.set()
                await release_event.wait()
            else:
                second_job_ran = True

        pool = JobWorkerPool(max_workers=1, runner=blocker_runner, store=store)
        await pool.start()

        id1, id2 = uuid4(), uuid4()
        req1 = JobSubmitRequest(topic="First Job", keywords=["first"], content_type="blog")
        req2 = JobSubmitRequest(topic="Second Job", keywords=["second"], content_type="blog")

        store.add(JobResponse(job_id=id1, status="pending", created_at=datetime.now(timezone.utc)))
        store.add(JobResponse(job_id=id2, status="pending", created_at=datetime.now(timezone.utc)))

        await pool.enqueue(id1, req1)
        await pool.enqueue(id2, req2)

        # Wait for first job to start running
        await started_event.wait()

        # Cancel second job while still queued
        cancelled = await pool.cancel_job(id2)
        assert cancelled is True

        job2 = store.get(id2)
        assert job2.status == "cancelled"
        assert "cancelled" in (job2.error_message or "").lower()

        # Release first job
        release_event.set()
        await pool._queue.join()
        await pool.stop()

        assert second_job_ran is False
        metrics = pool.get_metrics()
        assert metrics["total_cancelled"] == 1
        assert metrics["total_processed"] == 1

    async def test_cancel_running_job(self):
        store = InMemoryJobStore()
        job_running_event = asyncio.Event()

        async def long_running_runner(job_id, request):
            job_running_event.set()
            await asyncio.sleep(10.0)

        pool = JobWorkerPool(max_workers=1, runner=long_running_runner, store=store)
        await pool.start()

        job_id = uuid4()
        req = JobSubmitRequest(topic="Running Job Cancel Test", keywords=["cancel"], content_type="blog")
        store.add(JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc)))

        await pool.enqueue(job_id, req)
        await job_running_event.wait()

        # Cancel while actively running
        cancelled = await pool.cancel_job(job_id)
        assert cancelled is True

        await pool._queue.join()
        await pool.stop()

        job = store.get(job_id)
        assert job.status == "cancelled"
        assert job.completed_at is not None
        assert pool.get_metrics()["total_cancelled"] == 1

    async def test_cancel_terminal_states_returns_false(self):
        store = InMemoryJobStore()
        pool = JobWorkerPool(store=store)

        id_completed = uuid4()
        store.add(JobResponse(job_id=id_completed, status="completed", created_at=datetime.now(timezone.utc)))
        assert await pool.cancel_job(id_completed) is False

        id_failed = uuid4()
        store.add(JobResponse(job_id=id_failed, status="failed", created_at=datetime.now(timezone.utc)))
        assert await pool.cancel_job(id_failed) is False

        id_cancelled = uuid4()
        store.add(JobResponse(job_id=id_cancelled, status="cancelled", created_at=datetime.now(timezone.utc)))
        assert await pool.cancel_job(id_cancelled) is False

        # Non-existent
        assert await pool.cancel_job(uuid4()) is False


class TestJobWorkerPoolCancelEndpoints:
    def test_cancel_endpoint_pending_job_success_and_validations(self):
        client = TestClient(app)
        store = get_job_store()

        # 1. Create a pending job directly in store
        job_id = uuid4()
        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=datetime.now(timezone.utc),
        )
        store.add(job)

        # 2. Cancel the pending job
        cancel_res = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert cancel_res.status_code == 200
        data = cancel_res.json()
        assert data["job_id"] == str(job_id)
        assert data["status"] == "cancelled"

        # 3. Attempting to cancel already cancelled job yields 400
        repeat_cancel = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert repeat_cancel.status_code == 400
        assert "Cannot cancel job" in repeat_cancel.json()["detail"]

        # 4. Attempting to cancel completed job yields 400
        completed_id = uuid4()
        store.add(JobResponse(
            job_id=completed_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
        ))
        res_completed = client.post(f"/api/v1/jobs/{completed_id}/cancel")
        assert res_completed.status_code == 400
        assert "Cannot cancel job" in res_completed.json()["detail"]

    @pytest.mark.asyncio
    async def test_cancel_endpoint_with_active_worker_pool(self):
        started_event = asyncio.Event()

        async def pause_runner(job_id, request):
            started_event.set()
            await asyncio.sleep(5.0)

        custom_pool = JobWorkerPool(max_workers=1, runner=pause_runner)
        await custom_pool.start()
        set_worker_pool(custom_pool)

        client = TestClient(app)
        res = client.post(
            "/api/v1/jobs",
            json={"topic": "Active Pool Cancel Test", "keywords": ["test"], "content_type": "blog"}
        )
        assert res.status_code == 201
        job_id = res.json()["job_id"]

        # Wait until runner has started
        await started_event.wait()

        # Cancel while active
        cancel_res = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        await custom_pool.stop()

    def test_cancel_nonexistent_job_returns_404(self):
        client = TestClient(app)
        non_existent_id = uuid4()
        response = client.post(f"/api/v1/jobs/{non_existent_id}/cancel")
        assert response.status_code == 404
        assert "Job not found" in response.json()["detail"]

