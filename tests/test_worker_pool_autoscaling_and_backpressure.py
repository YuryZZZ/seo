"""Tests for JobWorkerPool dynamic autoscaling and queue backpressure controls.

Validates:
- Dynamic worker scale-up under burst queuing
- Idle worker scale-down after scale_down_idle_seconds
- min_workers floor preservation
- Queue capacity enforcement (max_queue_size)
- can_accept_jobs pre-flight admission checks
- HTTP 429 Too Many Requests with Retry-After headers on single and batch endpoints
- Pool stats telemetry with saturation_pct and is_backpressured
"""

import asyncio
import os
from typing import Any, Dict
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import JobSubmitRequest, BatchJobSubmitRequest
from src.api.worker_pool import (
    JobWorkerPool,
    PrioritizedJobItem,
    get_worker_pool,
    set_worker_pool,
)
from src.api.job_store import get_job_store, InMemoryJobStore


@pytest.fixture(autouse=True)
def reset_singletons():
    """Ensure clean singleton state before and after each test."""
    set_worker_pool(None)
    store = get_job_store()
    if isinstance(store, InMemoryJobStore):
        store.clear()
    yield
    set_worker_pool(None)
    if isinstance(store, InMemoryJobStore):
        store.clear()


@pytest.mark.asyncio
class TestWorkerPoolAutoscalingUnit:
    """Unit tests for autoscaling worker mechanics."""

    async def test_worker_pool_init_defaults_and_env(self, monkeypatch):
        # Default initialization
        pool = JobWorkerPool(max_workers=None, min_workers=None)
        assert pool.min_workers == 2
        assert pool.max_workers == 2
        assert pool.max_queue_size == 200
        assert pool.scale_down_idle_seconds == 5.0

        # Custom initialization
        pool_custom = JobWorkerPool(
            min_workers=3,
            max_workers=8,
            max_queue_size=50,
            scale_down_idle_seconds=1.5,
        )
        assert pool_custom.min_workers == 3
        assert pool_custom.max_workers == 8
        assert pool_custom.max_queue_size == 50
        assert pool_custom.scale_down_idle_seconds == 1.5

        # Min workers cannot exceed max workers
        pool_clamped = JobWorkerPool(min_workers=10, max_workers=4)
        assert pool_clamped.min_workers == 4
        assert pool_clamped.max_workers == 4

        # Environment variable overrides
        monkeypatch.setenv("MIN_JOB_CONCURRENCY", "2")
        monkeypatch.setenv("MAX_JOB_CONCURRENCY", "6")
        monkeypatch.setenv("JOB_QUEUE_MAX_SIZE", "100")
        monkeypatch.setenv("JOB_SCALE_DOWN_IDLE_SECONDS", "3.0")
        pool_env = JobWorkerPool()
        assert pool_env.min_workers == 2
        assert pool_env.max_workers == 6
        assert pool_env.max_queue_size == 100
        assert pool_env.scale_down_idle_seconds == 3.0

    async def test_starts_with_exact_min_workers(self):
        pool = JobWorkerPool(min_workers=2, max_workers=6)
        assert pool.is_running is False
        await pool.start()
        try:
            assert pool.is_running is True
            assert len(pool._workers) == 2
            metrics = pool.get_metrics()
            assert metrics["total_workers"] == 2
            assert metrics["min_workers"] == 2
            assert metrics["max_workers"] == 6
            assert metrics["idle_workers"] == 2
            assert metrics["active_workers"] == 0
        finally:
            await pool.stop()

    async def test_reactive_scale_up_under_load(self):
        started_events = [asyncio.Event(), asyncio.Event(), asyncio.Event()]
        release_event = asyncio.Event()

        async def slow_runner(job_id, req):
            idx = int(req.topic.split("-")[-1])
            started_events[idx].set()
            await release_event.wait()

        pool = JobWorkerPool(
            min_workers=1,
            max_workers=3,
            runner=slow_runner,
        )
        await pool.start()
        try:
            assert len(pool._workers) == 1

            # Enqueue 3 slow jobs
            for i in range(3):
                req = JobSubmitRequest(topic=f"job-{i}", keywords=["k"], content_type="blog")
                await pool.enqueue(uuid4(), req, priority=3)

            # Wait for all 3 jobs to be picked up concurrently by scaled up workers
            await asyncio.wait_for(
                asyncio.gather(*(evt.wait() for evt in started_events)),
                timeout=3.0,
            )

            # All 3 workers must have been spawned
            assert len(pool._workers) == 3
            metrics = pool.get_metrics()
            assert metrics["total_workers"] == 3
            assert metrics["active_workers"] == 3
            assert metrics["scale_up_count"] >= 2

            # Release jobs
            release_event.set()
            await pool.join()
        finally:
            release_event.set()
            await pool.stop()

    async def test_scale_down_idle_workers_to_min_workers(self):
        started_events = [asyncio.Event(), asyncio.Event()]
        release_event = asyncio.Event()

        async def controlled_runner(job_id, req):
            idx = int(req.topic.split("-")[-1])
            started_events[idx].set()
            await release_event.wait()

        pool = JobWorkerPool(
            min_workers=1,
            max_workers=2,
            scale_down_idle_seconds=0.2,
            runner=controlled_runner,
        )
        await pool.start()
        try:
            assert len(pool._workers) == 1

            # Enqueue 2 jobs to trigger scale up to 2 workers
            for i in range(2):
                req = JobSubmitRequest(topic=f"job-{i}", keywords=["k"], content_type="blog")
                await pool.enqueue(uuid4(), req, priority=3)

            await asyncio.wait_for(
                asyncio.gather(*(evt.wait() for evt in started_events)),
                timeout=3.0,
            )
            assert len(pool._workers) == 2

            # Finish jobs
            release_event.set()
            await pool.join()

            # Wait for scale_down_idle_seconds (0.2s) + grace period (0.3s)
            await asyncio.sleep(0.5)

            # Surplus worker should have exited, leaving exactly min_workers (1)
            assert len(pool._workers) == 1
            metrics = pool.get_metrics()
            assert metrics["total_workers"] == 1
            assert metrics["scale_down_count"] >= 1
        finally:
            release_event.set()
            await pool.stop()


@pytest.mark.asyncio
class TestQueueBackpressureUnit:
    """Unit tests for backpressure admission and queue capacity limits."""

    async def test_can_accept_jobs_admission_control(self):
        pool = JobWorkerPool(
            min_workers=1,
            max_workers=1,
            max_queue_size=3,
        )
        await pool.start()
        try:
            # Empty queue can accept 1, 2, or 3 jobs
            ok, retry_after, msg = pool.can_accept_jobs(1)
            assert ok is True
            assert retry_after == 0

            ok, retry_after, msg = pool.can_accept_jobs(3)
            assert ok is True

            # Reject request that exceeds total capacity upfront
            ok, retry_after, msg = pool.can_accept_jobs(4)
            assert ok is False
            assert retry_after == 10
            assert "saturated" in msg

            # Fill queue directly without running workers consuming them
            pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=1, payload=(uuid4(), None)))
            pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=2, payload=(uuid4(), None)))
            pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=3, payload=(uuid4(), None)))

            # Now queue is full (qsize >= 3)
            ok, retry_after, msg = pool.can_accept_jobs(1)
            assert ok is False
            assert retry_after == 5
            assert "saturated" in msg

            # Direct enqueue returns False when queue capacity is reached
            extra_req = JobSubmitRequest(topic="overflow", keywords=["k"], content_type="blog")
            enqueued = await pool.enqueue(uuid4(), extra_req, priority=1)
            assert enqueued is False
        finally:
            await pool.stop()

    async def test_get_metrics_backpressure_and_saturation(self):
        pool = JobWorkerPool(
            min_workers=1,
            max_workers=2,
            max_queue_size=10,
        )
        await pool.start()
        try:
            metrics = pool.get_metrics()
            assert metrics["queue_depth"] == 0
            assert metrics["max_queue_size"] == 10
            assert metrics["saturation_pct"] == 0.0
            assert metrics["is_backpressured"] is False
            assert metrics["scale_up_count"] == 0
            assert metrics["scale_down_count"] == 0

            # Add dummy items to queue
            for i in range(5):
                pool._queue.put_nowait(PrioritizedJobItem(priority=3, sequence=i, payload=(uuid4(), None)))

            metrics_loaded = pool.get_metrics()
            assert metrics_loaded["max_queue_size"] == 10
            assert metrics_loaded["queue_depth"] >= 4
            assert 40.0 <= metrics_loaded["saturation_pct"] <= 100.0
        finally:
            await pool.stop()


class TestBackpressureAPIIntegration:
    """Integration tests for HTTP 429 backpressure status on API endpoints."""

    def test_single_job_429_when_queue_saturated(self):
        test_pool = JobWorkerPool(
            min_workers=1,
            max_workers=1,
            max_queue_size=1,
        )
        test_pool._running = True
        # Fill queue to maximum capacity
        test_pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=1, payload=(uuid4(), None)))
        set_worker_pool(test_pool)

        client = TestClient(app)
        try:
            # Submission should be rejected with 429 Too Many Requests
            resp = client.post(
                "/api/v1/jobs",
                json={"topic": "Should be rejected", "keywords": ["seo"], "content_type": "blog"},
            )
            assert resp.status_code == 429
            assert "Retry-After" in resp.headers
            assert resp.headers["Retry-After"] == "5"
            data = resp.json()
            assert "saturated" in data["detail"].lower()
        finally:
            test_pool._running = False

    def test_batch_job_429_when_batch_exceeds_remaining_capacity(self):
        test_pool = JobWorkerPool(
            min_workers=1,
            max_workers=1,
            max_queue_size=3,
        )
        test_pool._running = True
        # Fill queue with 2 items, leaving only 1 available slot
        test_pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=1, payload=(uuid4(), None)))
        test_pool._queue.put_nowait(PrioritizedJobItem(priority=1, sequence=2, payload=(uuid4(), None)))
        set_worker_pool(test_pool)

        client = TestClient(app)
        try:
            # Batch of 2 items should be rejected because 2 + 2 > 3
            batch_payload = {
                "jobs": [
                    {"topic": "Batch 1", "keywords": ["seo"], "content_type": "blog"},
                    {"topic": "Batch 2", "keywords": ["geo"], "content_type": "blog"},
                ],
                "default_priority": "standard",
            }
            resp = client.post("/api/v1/jobs/batch", json=batch_payload)
            assert resp.status_code == 429
            assert "Retry-After" in resp.headers
            assert resp.headers["Retry-After"] == "10"
            data = resp.json()
            assert "saturated" in data["detail"].lower()
        finally:
            test_pool._running = False

    def test_pool_stats_endpoint_exposes_autoscaling_and_backpressure(self):
        test_pool = JobWorkerPool(
            min_workers=2,
            max_workers=5,
            max_queue_size=50,
            scale_down_idle_seconds=2.0,
        )
        test_pool._running = True
        set_worker_pool(test_pool)

        client = TestClient(app)
        try:
            resp = client.get("/api/v1/jobs/pool/stats")
            assert resp.status_code == 200
            data = resp.json()

            # Verify autoscaling fields
            assert data["min_workers"] == 2
            assert data["max_workers"] == 5
            assert data["scale_down_idle_seconds"] == 2.0
            assert data["scale_up_count"] == 0
            assert data["scale_down_count"] == 0

            # Verify backpressure fields
            assert data["max_queue_size"] == 50
            assert data["queue_depth"] == 0
            assert data["saturation_pct"] == 0.0
            assert data["is_backpressured"] is False
        finally:
            test_pool._running = False
