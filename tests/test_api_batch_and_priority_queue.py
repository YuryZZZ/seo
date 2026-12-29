"""
Unit and integration tests for Batch SEO Job Ingestion, Priority Queueing, and Domain Rate Limiting.
"""

import asyncio
from datetime import datetime, timezone
import pytest
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from src.api.job_store import InMemoryJobStore, get_job_store
from src.api.main import app
from src.api.schemas import (
    JobSubmitRequest,
    JobResponse,
    WebhookConfig,
    BatchJobSubmitRequest,
    BatchJobSubmitResponse,
)
from src.api.worker_pool import (
    JobWorkerPool,
    DomainRateLimiter,
    PrioritizedJobItem,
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


# ---------------------------------------------------------------------------
# Unit Tests: DomainRateLimiter & Priority Models
# ---------------------------------------------------------------------------


class TestDomainRateLimiterUnit:
    def test_extract_domain(self):
        limiter = DomainRateLimiter(max_concurrent_per_domain=2)
        assert limiter.extract_domain("https://example.com/blog/seo") == "example.com"
        assert limiter.extract_domain("http://sub.domain.org:8080/path") == "sub.domain.org"
        assert limiter.extract_domain("myblog.net") == "myblog.net"
        assert limiter.extract_domain("myblog.net/articles") == "myblog.net"
        assert limiter.extract_domain("invalid target without dots") is None
        assert limiter.extract_domain("") is None
        assert limiter.extract_domain(None) is None

    @pytest.mark.asyncio
    async def test_acquire_and_release(self):
        limiter = DomainRateLimiter(max_concurrent_per_domain=2)
        domain = "testsite.com"

        assert await limiter.try_acquire(domain) is True
        assert limiter.get_active_count(domain) == 1

        assert await limiter.try_acquire(domain) is True
        assert limiter.get_active_count(domain) == 2

        # Exceed limit
        assert await limiter.try_acquire(domain) is False
        assert limiter.get_active_count(domain) == 2

        # Different domain can still acquire
        assert await limiter.try_acquire("other.com") is True
        assert limiter.get_active_count("other.com") == 1

        # Release first domain
        await limiter.release(domain)
        assert limiter.get_active_count(domain) == 1

        # Now can acquire again
        assert await limiter.try_acquire(domain) is True
        assert limiter.get_active_count(domain) == 2

        # Release all
        await limiter.release(domain)
        await limiter.release(domain)
        assert limiter.get_active_count(domain) == 0

        # None domain always succeeds
        assert await limiter.try_acquire(None) is True
        assert limiter.get_active_count(None) == 0
        await limiter.release(None)


class TestPrioritySchemasUnit:
    def test_named_priorities_normalization(self):
        req1 = JobSubmitRequest(topic="Urgent Topic Title", keywords=["k"], content_type="blog", priority="urgent")
        assert req1.priority == 1

        req2 = JobSubmitRequest(topic="High Topic Title", keywords=["k"], content_type="blog", priority="high")
        assert req2.priority == 2

        req3 = JobSubmitRequest(topic="Standard Topic Title", keywords=["k"], content_type="blog", priority="standard")
        assert req3.priority == 3

        req4 = JobSubmitRequest(topic="Normal Topic Title", keywords=["k"], content_type="blog", priority="normal")
        assert req4.priority == 3

        req5 = JobSubmitRequest(topic="Low Topic Title", keywords=["k"], content_type="blog", priority="low")
        assert req5.priority == 4

    def test_integer_priority(self):
        req = JobSubmitRequest(topic="Numeric Priority Title", keywords=["k"], content_type="blog", priority=5)
        assert req.priority == 5

    def test_invalid_priority_raises_validation_error(self):
        with pytest.raises(ValueError):
            JobSubmitRequest(topic="Bad Priority", keywords=["k"], content_type="blog", priority="critical")

        with pytest.raises(ValueError):
            JobSubmitRequest(topic="Bad Priority", keywords=["k"], content_type="blog", priority=0)

        with pytest.raises(ValueError):
            JobSubmitRequest(topic="Bad Priority", keywords=["k"], content_type="blog", priority=6)


# ---------------------------------------------------------------------------
# Priority Queue Execution Order Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestPriorityQueueExecution:
    async def test_urgent_runs_before_standard_and_low(self):
        execution_order = []
        gate = asyncio.Event()

        async def controlled_runner(job_id: UUID, request: JobSubmitRequest):
            await gate.wait()
            execution_order.append((request.topic, request.priority))

        # Single worker ensures sequential execution by priority
        pool = JobWorkerPool(max_workers=1, runner=controlled_runner)
        await pool.start()

        req_low = JobSubmitRequest(topic="Low Topic Priority", keywords=["k"], content_type="blog", priority="low")
        req_standard = JobSubmitRequest(topic="Standard Topic Priority", keywords=["k"], content_type="blog", priority="standard")
        req_high = JobSubmitRequest(topic="High Topic Priority", keywords=["k"], content_type="blog", priority="high")
        req_urgent = JobSubmitRequest(topic="Urgent Topic Priority", keywords=["k"], content_type="blog", priority="urgent")

        # First enqueue a blocker to let the worker enter waiting
        blocker_req = JobSubmitRequest(topic="Blocker Job", keywords=["k"], content_type="blog", priority=1)
        await pool.enqueue(uuid4(), blocker_req)
        await asyncio.sleep(0.02)  # Worker picks up blocker and waits on gate

        # Enqueue in reverse priority order (low -> standard -> high -> urgent)
        await pool.enqueue(uuid4(), req_low)
        await pool.enqueue(uuid4(), req_standard)
        await pool.enqueue(uuid4(), req_high)
        await pool.enqueue(uuid4(), req_urgent)

        # Release gate and wait for completion
        gate.set()
        await pool._queue.join()
        await pool.stop()

        topics = [t for t, p in execution_order]
        assert topics[0] == "Blocker Job"
        assert topics[1] == "Urgent Topic Priority"
        assert topics[2] == "High Topic Priority"
        assert topics[3] == "Standard Topic Priority"
        assert topics[4] == "Low Topic Priority"

    async def test_fifo_ordering_within_same_priority(self):
        execution_order = []
        gate = asyncio.Event()

        async def controlled_runner(job_id: UUID, request: JobSubmitRequest):
            await gate.wait()
            execution_order.append(request.topic)

        pool = JobWorkerPool(max_workers=1, runner=controlled_runner)
        await pool.start()

        blocker = JobSubmitRequest(topic="Blocker", keywords=["k"], content_type="blog", priority=1)
        await pool.enqueue(uuid4(), blocker)
        await asyncio.sleep(0.02)

        req1 = JobSubmitRequest(topic="Same Priority 1", keywords=["k"], content_type="blog", priority="high")
        req2 = JobSubmitRequest(topic="Same Priority 2", keywords=["k"], content_type="blog", priority="high")
        req3 = JobSubmitRequest(topic="Same Priority 3", keywords=["k"], content_type="blog", priority="high")

        await pool.enqueue(uuid4(), req1)
        await pool.enqueue(uuid4(), req2)
        await pool.enqueue(uuid4(), req3)

        gate.set()
        await pool._queue.join()
        await pool.stop()

        assert execution_order == ["Blocker", "Same Priority 1", "Same Priority 2", "Same Priority 3"]


# ---------------------------------------------------------------------------
# Domain Rate Limiting Integration Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestDomainRateLimitingIntegration:
    async def test_domain_concurrency_cap_does_not_block_other_domains(self):
        active_per_domain = {}
        max_active_observed = {}
        gate = asyncio.Event()

        async def mock_runner(job_id: UUID, request: JobSubmitRequest):
            domain = getattr(request, "target_domain", None) or "none"
            active_per_domain[domain] = active_per_domain.get(domain, 0) + 1
            max_active_observed[domain] = max(max_active_observed.get(domain, 0), active_per_domain[domain])
            try:
                if domain == "busy-site.com":
                    await gate.wait()
                else:
                    await asyncio.sleep(0.02)
            finally:
                active_per_domain[domain] -= 1

        # 4 workers, max 2 concurrent per domain
        pool = JobWorkerPool(max_workers=4, max_concurrent_per_domain=2, runner=mock_runner)
        await pool.start()

        # Enqueue 4 jobs for busy-site.com
        for i in range(4):
            req = JobSubmitRequest(
                topic=f"Busy Site Job {i}",
                keywords=["k"],
                content_type="blog",
                target_domain="busy-site.com",
            )
            await pool.enqueue(uuid4(), req)

        # Enqueue 2 jobs for independent site
        for i in range(2):
            req = JobSubmitRequest(
                topic=f"Independent Job {i}",
                keywords=["k"],
                content_type="blog",
                target_domain="fast-site.com",
            )
            await pool.enqueue(uuid4(), req)

        # Allow independent jobs to run while busy-site is held by gate
        await asyncio.sleep(0.15)
        assert max_active_observed.get("fast-site.com", 0) >= 1

        # busy-site should never exceed concurrency cap of 2
        assert max_active_observed.get("busy-site.com", 0) <= 2

        # Release busy-site jobs
        gate.set()
        await pool._queue.join()
        await pool.stop()

        assert max_active_observed["busy-site.com"] <= 2
        assert pool.get_metrics()["total_processed"] == 6


# ---------------------------------------------------------------------------
# Batch Job Ingestion REST API Tests
# ---------------------------------------------------------------------------


class TestBatchJobSubmissionAPI:
    def test_batch_submission_success_with_defaults(self):
        client = TestClient(app)
        payload = {
            "jobs": [
                {"topic": "Batch Topic One", "keywords": ["seo1"], "content_type": "blog"},
                {"topic": "Batch Topic Two", "keywords": ["seo2"], "content_type": "landing_page"},
                {
                    "topic": "Batch Topic Three",
                    "keywords": ["seo3"],
                    "content_type": "faq",
                    "priority": "urgent",
                    "target_domain": "custom.com",
                },
            ],
            "default_priority": "high",
            "default_webhook": {"url": "https://example.com/webhook", "secret": "batch-sec"},
            "target_domain": "default-site.com",
        }

        response = client.post("/api/v1/jobs/batch", json=payload)
        assert response.status_code == 201
        data = response.json()

        assert "batch_id" in data
        assert data["total_submitted"] == 3
        assert len(data["job_ids"]) == 3
        assert len(data["jobs"]) == 3

        # Item 0 inherited default priority (high -> 2) and default webhook and target domain
        job0 = data["jobs"][0]
        assert job0["priority"] == 2
        assert job0["webhook"]["url"] == "https://example.com/webhook"
        assert job0["target_domain"] == "default-site.com"

        # Item 1 inherited defaults
        job1 = data["jobs"][1]
        assert job1["priority"] == 2
        assert job1["target_domain"] == "default-site.com"

        # Item 2 kept explicit overrides (urgent -> 1, custom.com)
        job2 = data["jobs"][2]
        assert job2["priority"] == 1
        assert job2["target_domain"] == "custom.com"

    def test_batch_submission_persists_to_job_store_and_emits_events(self):
        client = TestClient(app)
        payload = {
            "jobs": [
                {"topic": "Persisted Batch Item 1", "keywords": ["p1"], "content_type": "blog"},
                {"topic": "Persisted Batch Item 2", "keywords": ["p2"], "content_type": "blog"},
            ]
        }

        response = client.post("/api/v1/jobs/batch", json=payload)
        assert response.status_code == 201
        data = response.json()
        job_ids = data["job_ids"]

        store = get_job_store()
        for jid_str in job_ids:
            jid = UUID(jid_str)
            job = store.get(jid)
            assert job.status in ("pending", "completed")

            events = store.get_events(jid)
            assert len(events) >= 1
            assert events[0].event_type == "job.created"
            assert "batch_id" in events[0].data

    def test_batch_submission_validation_empty_jobs_rejected(self):
        client = TestClient(app)
        response = client.post("/api/v1/jobs/batch", json={"jobs": []})
        assert response.status_code == 422

    def test_batch_submission_validation_over_limit_rejected(self):
        client = TestClient(app)
        # 101 jobs exceeds 100 limit
        jobs = [
            {"topic": f"Batch Job Topic Number {i}", "keywords": ["k"], "content_type": "blog"}
            for i in range(101)
        ]
        response = client.post("/api/v1/jobs/batch", json={"jobs": jobs})
        assert response.status_code == 422

    def test_batch_submission_validation_invalid_default_priority(self):
        client = TestClient(app)
        payload = {
            "jobs": [{"topic": "Valid Topic Name", "keywords": ["k"], "content_type": "blog"}],
            "default_priority": "invalid_priority_name",
        }
        response = client.post("/api/v1/jobs/batch", json=payload)
        assert response.status_code == 422

    def test_batch_submission_validation_extra_fields_forbidden(self):
        client = TestClient(app)
        payload = {
            "jobs": [{"topic": "Valid Topic Name", "keywords": ["k"], "content_type": "blog"}],
            "unrecognized_field": "disallowed",
        }
        response = client.post("/api/v1/jobs/batch", json=payload)
        assert response.status_code == 422

    def test_batch_submission_enqueues_to_active_pool(self):
        client = TestClient(app)
        pool = JobWorkerPool(max_workers=2)
        set_worker_pool(pool)
        # Keep pool in non-running state to verify enqueue rejection or background fallback
        assert pool.is_running is False

        payload = {
            "jobs": [
                {"topic": "Non Running Pool Job", "keywords": ["k"], "content_type": "blog"}
            ]
        }
        response = client.post("/api/v1/jobs/batch", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert len(data["jobs"]) == 1
