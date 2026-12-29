"""
Tests for Webhook Delivery Audit Ledger, Dead-Letter Queue (DLQ),
Redrive Capabilities, and Server-Sent Events (SSE) Job Streaming.
"""

import asyncio
from datetime import datetime, timezone
import json
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
import pytest
import httpx
from fastapi.testclient import TestClient

from src.api.job_store import InMemoryJobStore, get_job_store
from src.api.main import app
from src.api.schemas import (
    JobEvent,
    JobProgress,
    JobResponse,
    WebhookConfig,
    WebhookDeliveryRecord,
)
from src.api.webhooks import (
    WebhookDispatcher,
    get_webhook_dispatcher,
    set_webhook_dispatcher,
)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_environment():
    from src.api.worker_pool import set_worker_pool
    set_worker_pool(None)
    store = get_job_store()
    store.clear()
    dispatcher = get_webhook_dispatcher()
    dispatcher.clear_deliveries()
    yield
    store.clear()
    dispatcher.clear_deliveries()
    set_worker_pool(None)


class TestWebhookDeliveryDLQ:
    @pytest.mark.asyncio
    async def test_webhook_delivery_record_created_on_success(self):
        mock_response = httpx.Response(200, json={"received": True})
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(url="https://example.com/webhook", max_retries=1)
        job_id = uuid4()

        success = await dispatcher.dispatch(
            webhook=webhook,
            event_type="job.completed",
            job_id=job_id,
            data={"post_title": "SEO Guide"},
        )

        assert success is True
        deliveries = dispatcher.list_deliveries(job_id=job_id)
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert rec.status == "delivered"
        assert rec.attempts == 1
        assert rec.last_status_code == 200
        assert rec.last_error is None
        assert rec.event_type == "job.completed"
        assert rec.job_id == job_id
        assert rec.url == "https://example.com/webhook"

    @pytest.mark.asyncio
    async def test_webhook_delivery_dlq_on_server_error_exhaustion(self):
        mock_response = httpx.Response(500, text="Internal Server Error")
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(url="https://example.com/webhook-fail", max_retries=2)
        job_id = uuid4()

        success = await dispatcher.dispatch(
            webhook=webhook,
            event_type="job.failed",
            job_id=job_id,
            data={"error": "Pipeline crash"},
        )

        assert success is False
        deliveries = dispatcher.list_deliveries(job_id=job_id)
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert rec.status == "exhausted"
        assert rec.attempts == 3  # Initial + 2 retries
        assert rec.last_status_code == 500
        assert "HTTP 500" in rec.last_error

    @pytest.mark.asyncio
    async def test_webhook_delivery_client_error_aborts_and_marks_failed(self):
        mock_response = httpx.Response(404, text="Webhook endpoint Not Found")
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(url="https://example.com/webhook-404", max_retries=3)
        job_id = uuid4()

        success = await dispatcher.dispatch(
            webhook=webhook,
            event_type="job.completed",
            job_id=job_id,
            data={"status": "ok"},
        )

        assert success is False
        deliveries = dispatcher.list_deliveries(job_id=job_id)
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert rec.status == "failed"
        assert rec.attempts == 1  # Aborted immediately on client error
        assert rec.last_status_code == 404
        assert "Client error HTTP 404" in rec.last_error

    @pytest.mark.asyncio
    async def test_webhook_delivery_exception_exhaustion(self):
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.ConnectError("Network unreachable")

        dispatcher = WebhookDispatcher(client=mock_client)
        webhook = WebhookConfig(url="https://unreachable.domain/webhook", max_retries=1)

        success = await dispatcher.dispatch(
            webhook=webhook,
            event_type="phase.completed",
            job_id="test-job-id",
            data={"phase": 2},
        )

        assert success is False
        deliveries = dispatcher.list_deliveries()
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert rec.status == "exhausted"
        assert rec.attempts == 2  # 1 initial + 1 retry
        assert "Network unreachable" in rec.last_error

    @pytest.mark.asyncio
    async def test_webhook_delivery_filtering_and_pagination(self):
        mock_ok = httpx.Response(200, json={"ok": True})
        mock_err = httpx.Response(500, text="Downstream error")
        mock_client = AsyncMock()
        dispatcher = WebhookDispatcher(client=mock_client)

        job_a = uuid4()
        job_b = uuid4()

        webhook_a = WebhookConfig(url="https://example.com/hookA", max_retries=0)
        webhook_b = WebhookConfig(url="https://example.com/hookB", max_retries=0)

        # 1. Job A: 2 deliveries (1 ok, 1 err)
        mock_client.post.return_value = mock_ok
        await dispatcher.dispatch(webhook_a, "job.created", job_a)
        mock_client.post.return_value = mock_err
        await dispatcher.dispatch(webhook_a, "job.failed", job_a)

        # 2. Job B: 1 delivery (ok)
        mock_client.post.return_value = mock_ok
        await dispatcher.dispatch(webhook_b, "job.completed", job_b)

        assert dispatcher.count_deliveries() == 3
        assert dispatcher.count_deliveries(job_id=job_a) == 2
        assert dispatcher.count_deliveries(job_id=job_b) == 1
        assert dispatcher.count_deliveries(status="delivered") == 2
        assert dispatcher.count_deliveries(status="exhausted") == 1

        # Pagination test
        page_1 = dispatcher.list_deliveries(limit=2, offset=0)
        assert len(page_1) == 2
        page_2 = dispatcher.list_deliveries(limit=2, offset=2)
        assert len(page_2) == 1

    @pytest.mark.asyncio
    async def test_webhook_redrive_successful(self):
        mock_client = AsyncMock()
        mock_client.post.return_value = httpx.Response(503, text="Service Unavailable")
        dispatcher = WebhookDispatcher(client=mock_client)

        webhook = WebhookConfig(url="https://example.com/retry-endpoint", max_retries=0)
        await dispatcher.dispatch(webhook, "job.completed", "job-100", data={"score": 95})

        deliveries = dispatcher.list_deliveries()
        assert len(deliveries) == 1
        delivery_id = deliveries[0].delivery_id
        assert deliveries[0].status == "exhausted"

        # Now server comes back online
        mock_client.post.return_value = httpx.Response(200, json={"ok": True})
        redriven_rec = await dispatcher.redrive_delivery(delivery_id)

        assert redriven_rec is not None
        assert redriven_rec.delivery_id == delivery_id
        assert redriven_rec.status == "delivered"
        assert redriven_rec.last_status_code == 200
        assert redriven_rec.last_error is None

    @pytest.mark.asyncio
    async def test_webhook_redrive_nonexistent_returns_none(self):
        dispatcher = WebhookDispatcher()
        result = await dispatcher.redrive_delivery("nonexistent-delivery-id")
        assert result is None


class TestWebhookAPIEndpoints:
    def test_api_list_deliveries_empty(self, client):
        response = client.get("/api/v1/webhooks/deliveries")
        assert response.status_code == 200
        data = response.json()
        assert data["deliveries"] == []
        assert data["total"] == 0
        assert data["offset"] == 0
        assert data["limit"] == 50

    def test_api_list_deliveries_with_records_and_filter(self, client):
        dispatcher = get_webhook_dispatcher()
        job_id = uuid4()
        rec1 = WebhookDeliveryRecord(
            delivery_id="deliv-1",
            job_id=job_id,
            event_type="job.completed",
            url="https://test.com/hook",
            status="delivered",
            attempts=1,
            last_status_code=200,
        )
        rec2 = WebhookDeliveryRecord(
            delivery_id="deliv-2",
            job_id=job_id,
            event_type="job.failed",
            url="https://test.com/hook",
            status="exhausted",
            attempts=3,
            last_status_code=500,
            last_error="HTTP 500",
        )
        dispatcher._deliveries["deliv-1"] = rec1
        dispatcher._deliveries["deliv-2"] = rec2

        # 1. Query all
        res_all = client.get("/api/v1/webhooks/deliveries")
        assert res_all.status_code == 200
        assert res_all.json()["total"] == 2

        # 2. Filter by status=exhausted
        res_dlq = client.get("/api/v1/webhooks/deliveries?status=exhausted")
        assert res_dlq.status_code == 200
        dlq_data = res_dlq.json()
        assert dlq_data["total"] == 1
        assert dlq_data["deliveries"][0]["delivery_id"] == "deliv-2"

        # 3. Filter by job_id
        res_job = client.get(f"/api/v1/webhooks/deliveries?job_id={job_id}")
        assert res_job.status_code == 200
        assert res_job.json()["total"] == 2

    def test_api_get_delivery_success(self, client):
        dispatcher = get_webhook_dispatcher()
        rec = WebhookDeliveryRecord(
            delivery_id="deliv-abc",
            event_type="job.created",
            url="https://test.com/hook",
            status="delivered",
            attempts=1,
            last_status_code=200,
        )
        dispatcher._deliveries["deliv-abc"] = rec

        response = client.get("/api/v1/webhooks/deliveries/deliv-abc")
        assert response.status_code == 200
        data = response.json()
        assert data["delivery_id"] == "deliv-abc"
        assert data["status"] == "delivered"

    def test_api_get_delivery_not_found(self, client):
        response = client.get("/api/v1/webhooks/deliveries/unknown-uuid")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_api_redrive_delivery_success(self, client):
        dispatcher = get_webhook_dispatcher()
        rec = WebhookDeliveryRecord(
            delivery_id="deliv-redrive",
            event_type="job.failed",
            url="https://test.com/redrive",
            status="exhausted",
            attempts=3,
            last_status_code=500,
        )
        dispatcher._deliveries["deliv-redrive"] = rec

        with patch.object(dispatcher, "dispatch", new_callable=AsyncMock) as mock_dispatch:
            mock_dispatch.return_value = True

            async def side_effect(*args, **kwargs):
                rec.status = "delivered"
                rec.last_status_code = 200
                return True

            mock_dispatch.side_effect = side_effect

            response = client.post("/api/v1/webhooks/deliveries/deliv-redrive/redrive")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "success"
            assert data["delivery_id"] == "deliv-redrive"
            assert data["delivery"]["status"] == "delivered"

    def test_api_redrive_delivery_not_found(self, client):
        response = client.post("/api/v1/webhooks/deliveries/missing-id/redrive")
        assert response.status_code == 404


class TestSSEJobStreaming:
    def test_stream_job_not_found(self, client):
        fake_id = str(uuid4())
        response = client.get(f"/api/v1/jobs/{fake_id}/stream")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_stream_completed_job(self, client):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)

        progress = JobProgress(
            progress_pct=100.0,
            current_phase=9,
            phase_name="Finalized",
            completed_phases=10,
            total_phases=10,
            completed_fields=200,
            total_fields=200,
            message="Execution completed",
            updated_at=now,
        )
        job = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=now,
            completed_at=now,
            progress=progress,
        )
        store.add(job)

        # Add events
        event1 = JobEvent(
            event_id="evt-1",
            job_id=job_id,
            event_type="job.created",
            message="Job queued",
            data={},
        )
        event2 = JobEvent(
            event_id="evt-2",
            job_id=job_id,
            event_type="job.completed",
            message="Job finished",
            data={},
        )
        store.add_event(job_id, event1)
        store.add_event(job_id, event2)

        response = client.get(f"/api/v1/jobs/{job_id}/stream")
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["Content-Type"]

        content = response.text
        assert "event: job.created" in content
        assert "event: job.completed" in content
        assert "event: job.progress" in content
        assert "event: job.status" in content
        assert '"status": "completed"' in content

    def test_stream_failed_job_terminal_status(self, client):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)

        job = JobResponse(
            job_id=job_id,
            status="failed",
            created_at=now,
            completed_at=now,
            error_message="Database lock timeout",
        )
        store.add(job)

        response = client.get(f"/api/v1/jobs/{job_id}/stream")
        assert response.status_code == 200
        content = response.text
        assert "event: job.status" in content
        assert '"status": "failed"' in content
        assert "Database lock timeout" in content

    def test_stream_resume_with_last_event_id(self, client):
        store = get_job_store()
        job_id = uuid4()
        now = datetime.now(timezone.utc)

        job = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=now,
            completed_at=now,
        )
        store.add(job)

        evt_a = JobEvent(
            event_id="evt-101",
            job_id=job_id,
            event_type="phase.started",
            message="Phase 1",
            data={},
        )
        evt_b = JobEvent(
            event_id="evt-102",
            job_id=job_id,
            event_type="phase.completed",
            message="Phase 1 complete",
            data={},
        )
        store.add_event(job_id, evt_a)
        store.add_event(job_id, evt_b)

        # Resume from evt-101
        response = client.get(
            f"/api/v1/jobs/{job_id}/stream",
            headers={"Last-Event-ID": "evt-101"}
        )
        assert response.status_code == 200
        content = response.text
        # evt-101 should be skipped, evt-102 should be delivered
        assert "evt-101" not in content
        assert "evt-102" in content
        assert "phase.completed" in content
