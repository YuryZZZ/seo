"""
Comprehensive Test Suite for Real-Time Job Progress Tracking,
Event Streaming & Webhook Dispatch.
"""

import asyncio
from datetime import datetime, timezone
import json
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
import pytest
import httpx
from fastapi.testclient import TestClient

from src.api.job_store import InMemoryJobStore, SQLiteJobStore, get_job_store
from src.api.main import app
from src.api.schemas import (
    JobEvent,
    JobProgress,
    JobResponse,
    JobSubmitRequest,
    WebhookConfig,
)
from src.api.webhooks import (
    WebhookDispatcher,
    compute_signature,
    get_webhook_dispatcher,
    is_event_subscribed,
    verify_signature,
)
from src.api.routes.jobs import run_orchestrator_job


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_job_store():
    from src.api.worker_pool import set_worker_pool
    set_worker_pool(None)
    store = get_job_store()
    store.clear()
    yield
    store.clear()
    set_worker_pool(None)


class TestWebhookSecurityAndMatching:
    def test_compute_and_verify_signature_valid(self):
        secret = "super_secret_webhook_token"
        payload = json.dumps({"event": "job.completed", "job_id": "12345"}).encode("utf-8")

        signature = compute_signature(secret, payload)
        assert len(signature) == 64  # SHA-256 hex is 64 characters
        assert verify_signature(secret, payload, signature) is True

    def test_verify_signature_sha256_prefix(self):
        secret = "test_secret_123"
        payload = b'{"hello":"world"}'
        raw_sig = compute_signature(secret, payload)
        prefixed_sig = f"sha256={raw_sig}"

        assert verify_signature(secret, payload, prefixed_sig) is True

    def test_verify_signature_tampered_payload(self):
        secret = "valid_secret"
        payload = b'{"key":"original"}'
        sig = compute_signature(secret, payload)

        tampered_payload = b'{"key":"tampered"}'
        assert verify_signature(secret, tampered_payload, sig) is False
        assert verify_signature("wrong_secret", payload, sig) is False

    def test_verify_signature_missing_inputs(self):
        payload = b"{}"
        sig = compute_signature("sec", payload)
        assert verify_signature("", payload, sig) is False
        assert verify_signature("sec", payload, "") is False
        assert verify_signature(None, payload, sig) is False

    def test_is_event_subscribed_wildcard(self):
        cfg = WebhookConfig(url="https://example.com/hook", events=["*"])
        assert is_event_subscribed(cfg, "job.started") is True
        assert is_event_subscribed(cfg, "job.completed") is True
        assert is_event_subscribed(cfg, "job.failed") is True
        assert is_event_subscribed(cfg, "job.cancelled") is True

    def test_is_event_subscribed_exact_and_filtering(self):
        cfg = WebhookConfig(url="https://example.com/hook", events=["job.completed", "job.failed"])
        assert is_event_subscribed(cfg, "job.completed") is True
        assert is_event_subscribed(cfg, "job.failed") is True
        assert is_event_subscribed(cfg, "job.started") is False
        assert is_event_subscribed(cfg, "job.cancelled") is False

    def test_is_event_subscribed_empty_events_defaults_to_all(self):
        cfg = WebhookConfig(url="https://example.com/hook", events=[])
        assert is_event_subscribed(cfg, "job.anything") is True


@pytest.mark.asyncio
class TestWebhookDispatcher:
    async def test_dispatch_success_delivers_payload_and_headers(self):
        dispatcher = WebhookDispatcher()
        job_id = uuid4()
        config = WebhookConfig(
            url="https://client.site/webhook",
            secret="test_hmac_secret",
            events=["job.completed"],
        )

        sent_requests = []

        def mock_handler(request: httpx.Request):
            sent_requests.append((request, request.read()))
            return httpx.Response(200, json={"received": True})

        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with patch.object(dispatcher, "_client", client):
                success = await dispatcher.dispatch(
                    webhook=config,
                    event_type="job.completed",
                    job_id=job_id,
                    data={"post_id": 999, "slug": "ai-seo"},
                )

        assert success is True
        assert len(sent_requests) == 1
        req, body_bytes = sent_requests[0]
        assert str(req.url) == "https://client.site/webhook"
        assert req.headers["Content-Type"] == "application/json"
        assert req.headers["X-SEO-Event"] == "job.completed"
        assert "X-SEO-Delivery" in req.headers
        assert "X-SEO-Signature" in req.headers

        # Verify delivered body and signature
        data = json.loads(body_bytes.decode("utf-8"))
        assert data["event"] == "job.completed"
        assert data["job_id"] == str(job_id)
        assert data["data"]["post_id"] == 999
        assert verify_signature("test_hmac_secret", body_bytes, req.headers["X-SEO-Signature"]) is True

    async def test_dispatch_skips_unsubscribed_events(self):
        dispatcher = WebhookDispatcher()
        config = WebhookConfig(
            url="https://client.site/webhook",
            events=["job.failed"],
        )

        sent = False

        def mock_handler(request: httpx.Request):
            nonlocal sent
            sent = True
            return httpx.Response(200)

        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with patch.object(dispatcher, "_client", client):
                result = await dispatcher.dispatch(config, "job.completed", uuid4(), {})

        assert result is True
        assert sent is False

    async def test_dispatch_retries_on_500_and_succeeds(self):
        dispatcher = WebhookDispatcher()
        config = WebhookConfig(
            url="https://client.site/webhook",
            events=["*"],
            max_retries=2,
        )

        attempts = 0

        def mock_handler(request: httpx.Request):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(500, text="Internal Server Error")
            return httpx.Response(200, json={"ok": True})

        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with patch.object(dispatcher, "_client", client):
                with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                    success = await dispatcher.dispatch(config, "job.started", uuid4(), {})

        assert success is True
        assert attempts == 2
        assert mock_sleep.call_count == 1

    async def test_dispatch_exhausts_retries_on_continuous_500(self):
        dispatcher = WebhookDispatcher()
        config = WebhookConfig(
            url="https://client.site/webhook",
            events=["*"],
            max_retries=2,
        )

        attempts = 0

        def mock_handler(request: httpx.Request):
            nonlocal attempts
            attempts += 1
            return httpx.Response(502, text="Bad Gateway")

        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with patch.object(dispatcher, "_client", client):
                with patch("asyncio.sleep", new_callable=AsyncMock):
                    success = await dispatcher.dispatch(config, "job.started", uuid4(), {})

        assert success is False
        assert attempts == 3  # Initial + 2 retries

    async def test_dispatch_no_retry_on_client_error_400(self):
        dispatcher = WebhookDispatcher()
        config = WebhookConfig(
            url="https://client.site/webhook",
            events=["*"],
            max_retries=3,
        )

        attempts = 0

        def mock_handler(request: httpx.Request):
            nonlocal attempts
            attempts += 1
            return httpx.Response(400, text="Bad Request")

        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with patch.object(dispatcher, "_client", client):
                with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                    success = await dispatcher.dispatch(config, "job.started", uuid4(), {})

        assert success is False
        assert attempts == 1
        assert mock_sleep.call_count == 0

    async def test_dispatch_background_fire_and_forget(self):
        dispatcher = WebhookDispatcher()
        config = WebhookConfig(url="https://client.site/webhook", events=["*"])

        with patch.object(dispatcher, "dispatch", new_callable=AsyncMock) as mock_dispatch:
            mock_dispatch.return_value = True
            dispatcher.dispatch_background(config, "job.started", uuid4(), {"a": 1})
            await asyncio.sleep(0.05)
            assert mock_dispatch.call_count == 1


class TestJobStoreEventTracking:
    def test_in_memory_store_event_recording_and_ordering(self):
        store = InMemoryJobStore()
        job_id = uuid4()
        now = datetime.now(timezone.utc)

        evt1 = JobEvent(
            event_id=str(uuid4()),
            job_id=job_id,
            event_type="job.created",
            timestamp=now,
            message="Job created",
            data={"status": "pending"},
        )
        evt2 = JobEvent(
            event_id=str(uuid4()),
            job_id=job_id,
            event_type="job.started",
            timestamp=now,
            message="Job executing",
            data={"status": "running"},
        )
        store.add_event(job_id, evt1)
        store.add_event(job_id, evt2)

        events = store.get_events(job_id)
        assert len(events) == 2
        assert events[0].event_type == "job.created"
        assert events[1].event_type == "job.started"
        assert events[0].data["status"] == "pending"

    def test_in_memory_store_delete_and_clear_cascades_events(self):
        store = InMemoryJobStore()
        job_id = uuid4()
        evt = JobEvent(
            event_id=str(uuid4()),
            job_id=job_id,
            event_type="job.created",
            timestamp=datetime.now(timezone.utc),
            message="Job created",
        )
        store.add_event(job_id, evt)
        assert len(store.get_events(job_id)) == 1

        store.delete(job_id)
        assert len(store.get_events(job_id)) == 0

        # Test clear
        store.add_event(job_id, evt)
        assert len(store.get_events(job_id)) == 1
        store.clear()
        assert len(store.get_events(job_id)) == 0

    def test_sqlite_store_events_persistence(self):
        store = SQLiteJobStore(db_path=":memory:")
        job_id = uuid4()
        now = datetime.now(timezone.utc)

        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=now,
            progress=JobProgress(progress_pct=15.0, message="Working", updated_at=now),
        )
        store.add(job)

        evt = JobEvent(
            event_id=str(uuid4()),
            job_id=job_id,
            event_type="job.progress",
            timestamp=now,
            message="Phase 1 complete",
            data={"phase": 1, "score": 95},
        )
        store.add_event(job_id, evt)

        fetched_job = store.get(job_id)
        assert fetched_job is not None
        assert fetched_job.progress.progress_pct == 15.0

        events = store.get_events(job_id)
        assert len(events) == 1
        assert events[0].event_type == "job.progress"
        assert events[0].message == "Phase 1 complete"
        assert events[0].data["phase"] == 1
        assert events[0].data["score"] == 95

        # Cascading delete
        assert store.delete(job_id) is True
        assert len(store.get_events(job_id)) == 0
        store.close()


class TestJobProgressAndEventEndpoints:
    def test_submit_job_initializes_progress_and_webhook(self, client):
        req_data = {
            "topic": "LLM SEO Optimization",
            "keywords": ["llm seo", "ai content"],
            "content_type": "blog",
            "webhook": {
                "url": "https://example.com/seo-webhook",
                "secret": "sec123",
                "events": ["job.completed", "job.failed"],
                "max_retries": 2,
            },
        }
        res = client.post("/api/v1/jobs", json=req_data)
        assert res.status_code == 201
        data = res.json()
        assert data["status"] == "pending"
        assert data["progress"] is not None
        assert data["progress"]["progress_pct"] == 0.0
        assert data["progress"]["phase_name"] == "Pending Execution"
        assert data["webhook"] is not None
        assert data["webhook"]["url"] == "https://example.com/seo-webhook"
        assert data["webhook"]["events"] == ["job.completed", "job.failed"]

    def test_get_job_progress_endpoint(self, client):
        req_data = {
            "topic": "Enterprise Search Strategies",
            "keywords": ["enterprise seo"],
            "content_type": "landing_page",
        }
        create_res = client.post("/api/v1/jobs", json=req_data)
        assert create_res.status_code == 201
        job_id = create_res.json()["job_id"]

        prog_res = client.get(f"/api/v1/jobs/{job_id}/progress")
        assert prog_res.status_code == 200
        prog_data = prog_res.json()
        assert "progress_pct" in prog_data
        assert "phase_name" in prog_data
        assert "completed_phases" in prog_data
        assert "total_phases" in prog_data

    def test_get_job_progress_not_found(self, client):
        random_id = uuid4()
        res = client.get(f"/api/v1/jobs/{random_id}/progress")
        assert res.status_code == 404
        assert res.json()["detail"] == "Job not found"

    def test_get_job_events_endpoint(self, client):
        req_data = {
            "topic": "Automated Meta Descriptions",
            "keywords": ["meta tags"],
            "content_type": "blog",
        }
        create_res = client.post("/api/v1/jobs", json=req_data)
        assert create_res.status_code == 201
        job_id = create_res.json()["job_id"]

        events_res = client.get(f"/api/v1/jobs/{job_id}/events")
        assert events_res.status_code == 200
        events_data = events_res.json()
        assert len(events_data) >= 1
        assert events_data[0]["event_type"] == "job.created"
        assert events_data[0]["job_id"] == job_id

    def test_get_job_events_not_found(self, client):
        random_id = uuid4()
        res = client.get(f"/api/v1/jobs/{random_id}/events")
        assert res.status_code == 404
        assert res.json()["detail"] == "Job not found"

    def test_cancel_job_records_event_and_triggers_webhook(self, client):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)
        webhook_config = WebhookConfig(
            url="https://example.com/cancel-hook",
            secret="sec456",
            events=["*"],
        )
        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=now,
            webhook=webhook_config,
            progress=JobProgress(progress_pct=0.0, message="Queued", updated_at=now),
        )
        store.add(job)
        store.add_event(
            job_id,
            JobEvent(
                event_id=str(uuid4()),
                job_id=job_id,
                event_type="job.created",
                timestamp=now,
                message="Job created",
            ),
        )

        with patch("src.api.routes.jobs.get_webhook_dispatcher") as mock_get_dispatcher:
            mock_dispatcher = MagicMock()
            mock_get_dispatcher.return_value = mock_dispatcher

            cancel_res = client.post(f"/api/v1/jobs/{job_id}/cancel")
            assert cancel_res.status_code == 200
            assert cancel_res.json()["status"] == "cancelled"
            assert mock_dispatcher.dispatch_background.call_count == 1
            call_args = mock_dispatcher.dispatch_background.call_args[0]
            assert call_args[1] == "job.cancelled"
            assert str(call_args[2]) == str(job_id)

        # Check recorded events
        events_res = client.get(f"/api/v1/jobs/{job_id}/events")
        assert events_res.status_code == 200
        evts = [e["event_type"] for e in events_res.json()]
        assert "job.created" in evts
        assert "job.cancelled" in evts


@pytest.mark.asyncio
class TestEndToEndJobLifecycleAndNotifications:
    async def test_job_execution_progress_and_webhook_dispatch(self):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)
        webhook_cfg = WebhookConfig(
            url="https://example.com/notifications",
            secret="notif_sec",
            events=["*"],
        )
        req = JobSubmitRequest(
            topic="Technical Site Architecture",
            keywords=["technical seo"],
            content_type="blog",
            webhook=webhook_cfg,
        )

        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=now,
            webhook=webhook_cfg,
            progress=JobProgress(progress_pct=0.0, message="Queued", updated_at=now),
        )
        store.add(job)
        store.add_event(
            job_id,
            JobEvent(
                event_id=str(uuid4()),
                job_id=job_id,
                event_type="job.created",
                timestamp=now,
                message="Job created",
            ),
        )

        with patch("src.api.routes.jobs.get_webhook_dispatcher") as mock_dispatcher_fn:
            mock_dispatcher = MagicMock()
            mock_dispatcher_fn.return_value = mock_dispatcher

            await run_orchestrator_job(job_id, req)

            # Webhook dispatch should have been triggered for job.started and job.completed
            assert mock_dispatcher.dispatch_background.call_count == 2
            events_dispatched = [c[0][1] for c in mock_dispatcher.dispatch_background.call_args_list]
            assert "job.started" in events_dispatched
            assert "job.completed" in events_dispatched

        completed_job = store.get(job_id)
        assert completed_job.status == "completed"
        assert completed_job.progress.progress_pct == 100.0
        assert completed_job.progress.phase_name == "Completed"

        events = store.get_events(job_id)
        event_types = [e.event_type for e in events]
        assert "job.created" in event_types
        assert "job.started" in event_types
        assert "job.completed" in event_types

    async def test_job_failure_records_event_and_dispatches_webhook(self):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)
        webhook_cfg = WebhookConfig(
            url="https://example.com/notifications",
            secret="notif_sec",
            events=["job.failed"],
        )
        req = JobSubmitRequest(
            topic="Failing Job Analysis",
            keywords=["failure test"],
            content_type="blog",
            webhook=webhook_cfg,
        )

        job = JobResponse(
            job_id=job_id,
            status="pending",
            created_at=now,
            webhook=webhook_cfg,
            progress=JobProgress(progress_pct=0.0, message="Pending", updated_at=now),
        )
        store.add(job)

        with patch("src.api.routes.jobs.get_webhook_dispatcher") as mock_dispatcher_fn:
            mock_dispatcher = MagicMock()
            mock_dispatcher_fn.return_value = mock_dispatcher

            # Patch orchestrator to raise exception
            with patch("src.orchestrator.SEOGEOOrchestrator.execute_phase", side_effect=RuntimeError("Simulated pipeline breakdown")):
                await run_orchestrator_job(job_id, req)

            assert mock_dispatcher.dispatch_background.call_count == 2
            events_sent = [c[0][1] for c in mock_dispatcher.dispatch_background.call_args_list]
            assert "job.started" in events_sent
            assert "job.failed" in events_sent
            failed_call = [c for c in mock_dispatcher.dispatch_background.call_args_list if c[0][1] == "job.failed"][0]
            assert "Simulated pipeline breakdown" in failed_call[0][3]["error"]

        failed_job = store.get(job_id)
        assert failed_job.status == "failed"
        assert "Simulated pipeline breakdown" in failed_job.error_message
        assert "Simulated pipeline breakdown" in failed_job.progress.message

        events = store.get_events(job_id)
        event_types = [e.event_type for e in events]
        assert "job.failed" in event_types
