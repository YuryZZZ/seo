"""
Resilience, Cancellation, Timeout, and Retry tests for JobWorkerPool and FastAPI jobs API.
"""

import asyncio
from datetime import datetime, timezone
import pytest
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.job_store import get_job_store, InMemoryJobStore, set_job_store
from src.api.main import app
from src.api.schemas import JobSubmitRequest, JobResponse
from src.api.worker_pool import (
    JobWorkerPool,
    get_worker_pool,
    set_worker_pool,
)


@pytest.fixture(autouse=True)
def clean_stores_and_pool():
    """Ensure clean stores and worker pool for every test."""
    store = get_job_store()
    store.clear()

    yield

    pool = get_worker_pool()
    if pool and pool.is_running:
        asyncio.run(pool.stop(timeout=1.0))
    set_worker_pool(None)
    store.clear()


@pytest.mark.asyncio
class TestWorkerPoolCancellation:
    async def test_cancel_nonexistent_job(self):
        pool = JobWorkerPool(max_workers=1)
        result = await pool.cancel_job(uuid4())
        assert result is False

    async def test_cancel_already_completed_job(self):
        store = get_job_store()
        job_id = uuid4()
        job = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc)
        )
        store.add(job)

        pool = JobWorkerPool(max_workers=1, store=store)
        result = await pool.cancel_job(job_id)
        assert result is False

    async def test_cancel_queued_job_before_worker_picks_it_up(self):
        store = get_job_store()
        executed = []

        async def worker_runner(job_id, request):
            executed.append(job_id)

        # Worker pool with 1 worker that is blocked by a long task
        blocker_event = asyncio.Event()

        async def blocking_runner(job_id, request):
            executed.append(job_id)
            await blocker_event.wait()

        pool = JobWorkerPool(max_workers=1, runner=blocking_runner, store=store)
        await pool.start()

        id1 = uuid4()
        job1 = JobResponse(job_id=id1, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job1)
        await pool.enqueue(id1, JobSubmitRequest(topic="Job 1 Topic", keywords=["k1"], content_type="blog"))

        id2 = uuid4()
        job2 = JobResponse(job_id=id2, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job2)
        await pool.enqueue(id2, JobSubmitRequest(topic="Job 2 Topic", keywords=["k2"], content_type="blog"))

        # Allow job1 to start running
        await asyncio.sleep(0.02)

        # Cancel job2 while still queued
        cancel_success = await pool.cancel_job(id2)
        assert cancel_success is True

        # Unblock job1 so worker can drain
        blocker_event.set()
        await pool._queue.join()
        await pool.stop()

        # Job1 ran, job2 was discarded
        assert id1 in executed
        assert id2 not in executed
        assert store.get(id2).status == "cancelled"

    async def test_cancel_active_running_job(self):
        store = get_job_store()
        started_event = asyncio.Event()

        async def long_runner(job_id, request):
            started_event.set()
            await asyncio.sleep(2.0)

        pool = JobWorkerPool(max_workers=1, runner=long_runner, store=store)
        await pool.start()

        job_id = uuid4()
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)
        await pool.enqueue(job_id, JobSubmitRequest(topic="Long Running Topic", keywords=["test"], content_type="blog"))

        await started_event.wait()
        # Active job cancellation
        assert await pool.cancel_job(job_id) is True

        await pool._queue.join()
        await pool.stop()

        cancelled_job = store.get(job_id)
        assert cancelled_job.status == "cancelled"
        assert "cancelled" in cancelled_job.error_message.lower()
        assert pool.get_metrics()["total_cancelled"] >= 1


@pytest.mark.asyncio
class TestWorkerPoolTimeout:
    async def test_job_execution_timeout(self):
        store = get_job_store()

        async def hanging_runner(job_id, request):
            await asyncio.sleep(0.5)

        # 0.05s timeout
        pool = JobWorkerPool(max_workers=1, job_timeout=0.05, runner=hanging_runner, store=store)
        await pool.start()

        job_id = uuid4()
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)
        await pool.enqueue(job_id, JobSubmitRequest(topic="Hanging Topic", keywords=["hang"], content_type="blog"))

        await pool._queue.join()
        await pool.stop()

        timed_out_job = store.get(job_id)
        assert timed_out_job.status == "failed"
        assert "timed out after 0.05 seconds" in timed_out_job.error_message
        assert pool.get_metrics()["total_failed"] == 1


@pytest.mark.asyncio
class TestWorkerPoolRetryMechanics:
    async def test_job_succeeds_on_retry(self):
        store = get_job_store()
        attempts = 0

        async def flaking_runner(job_id, request):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionError("Transient network glitch")
            await asyncio.sleep(0.01)

        pool = JobWorkerPool(max_workers=1, max_retries=2, runner=flaking_runner, store=store)
        await pool.start()

        job_id = uuid4()
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)
        await pool.enqueue(job_id, JobSubmitRequest(topic="Flaking Topic", keywords=["flake"], content_type="blog"))

        await pool._queue.join()
        await pool.stop()

        final_job = store.get(job_id)
        assert attempts == 2
        assert final_job.retry_count == 1
        assert pool.get_metrics()["total_retried"] == 1
        assert pool.get_metrics()["total_processed"] == 1

    async def test_job_fails_after_retries_exhausted(self):
        store = get_job_store()
        attempts = 0

        async def failing_runner(job_id, request):
            nonlocal attempts
            attempts += 1
            raise ValueError("Persistent bug")

        pool = JobWorkerPool(max_workers=1, max_retries=2, runner=failing_runner, store=store)
        await pool.start()

        job_id = uuid4()
        job = JobResponse(job_id=job_id, status="pending", created_at=datetime.now(timezone.utc))
        store.add(job)
        await pool.enqueue(job_id, JobSubmitRequest(topic="Persistent Fail Topic", keywords=["fail"], content_type="blog"))

        await pool._queue.join()
        await pool.stop()

        final_job = store.get(job_id)
        assert attempts == 3  # Initial + 2 retries
        assert final_job.status == "failed"
        assert "Persistent bug" in final_job.error_message
        assert pool.get_metrics()["total_failed"] == 1
        assert pool.get_metrics()["total_retried"] == 2


class TestJobCancelAPIEndpoints:
    def test_cancel_nonexistent_job_returns_404(self):
        client = TestClient(app)
        response = client.post(f"/api/v1/jobs/{uuid4()}/cancel")
        assert response.status_code == 404
        assert response.json()["detail"] == "Job not found"

    def test_cancel_completed_job_returns_400(self):
        store = get_job_store()
        job_id = uuid4()
        store.add(JobResponse(
            job_id=job_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc)
        ))

        client = TestClient(app)
        response = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert response.status_code == 400
        assert "Cannot cancel job in 'completed' status" in response.json()["detail"]

    def test_cancel_pending_job_success(self):
        store = get_job_store()
        job_id = uuid4()
        store.add(JobResponse(
            job_id=job_id,
            status="pending",
            created_at=datetime.now(timezone.utc)
        ))

        client = TestClient(app)
        response = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert response.status_code == 200
        data = response.json()
        assert data["job_id"] == str(job_id)
        assert data["status"] == "cancelled"
        assert "cancelled" in data["error_message"].lower()
