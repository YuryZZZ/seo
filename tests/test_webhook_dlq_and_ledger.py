"""
Comprehensive Test Suite for Webhook Delivery Audit Ledger,
Dead-Letter Queue (DLQ), and Failed Notification Redrive.
"""

import asyncio
from datetime import datetime, timezone
import json
from typing import Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
import pytest
import httpx
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import (
    WebhookConfig,
    WebhookDeliveryRecord,
    WebhookDeliveryStatus,
    WebhookRedriveResponse,
)
from src.api.webhooks import (
    WebhookDispatcher,
    compute_signature,
    get_webhook_dispatcher,
    set_webhook_dispatcher,
    verify_signature,
)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_webhook_ledger():
    dispatcher = get_webhook_dispatcher()
    dispatcher.clear_deliveries()
    yield
    dispatcher.clear_deliveries()


class TestWebhookLedgerAndDLQStore:
    @pytest.mark.asyncio
    async def test_delivery_record_creation_on_dispatch_success(self):
        job_id = uuid4()
        webhook_cfg = WebhookConfig(
            url="https://example.com/webhook",
            secret="audit_secret",
            max_retries=2,
        )

        mock_resp = MagicMock()
        mock_resp.is_success = True
        mock_resp.status_code = 200

        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_resp)

        dispatcher = WebhookDispatcher(client=mock_http_client)
        success = await dispatcher.dispatch(
            webhook=webhook_cfg,
            event_type="job.completed",
            job_id=job_id,
            data={"status": "all_good"},
        )

        assert success is True
        deliveries = dispatcher.list_deliveries()
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert str(rec.job_id) == str(job_id)
        assert rec.event_type == "job.completed"
        assert rec.url == "https://example.com/webhook"
        assert rec.status == "delivered"
        assert rec.attempts == 1
        assert rec.last_status_code == 200
        assert rec.last_error is None
        assert rec.payload["data"]["status"] == "all_good"

    @pytest.mark.asyncio
    async def test_delivery_record_creation_on_dispatch_400_aborts_to_failed(self):
        job_id = uuid4()
        webhook_cfg = WebhookConfig(
            url="https://example.com/webhook",
            max_retries=3,
        )

        mock_resp = MagicMock()
        mock_resp.is_success = False
        mock_resp.status_code = 400

        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_resp)

        dispatcher = WebhookDispatcher(client=mock_http_client)
        success = await dispatcher.dispatch(
            webhook=webhook_cfg,
            event_type="job.failed",
            job_id=job_id,
            data={"error": "bad request"},
        )

        assert success is False
        deliveries = dispatcher.list_deliveries()
        assert len(deliveries) == 1
        rec = deliveries[0]
        assert rec.status == "failed"
        assert rec.attempts == 1  # 400 does not retry
        assert rec.last_status_code == 400
        assert "Client error HTTP 400" in (rec.last_error or "")

    @pytest.mark.asyncio
    async def test_delivery_record_retries_and_dead_letter_exhaustion(self):
        job_id = uuid4()
        webhook_cfg = WebhookConfig(
            url="https://example.com/failing_webhook",
            max_retries=2,
            timeout_seconds=5.0,
        )

        mock_resp = MagicMock()
        mock_resp.is_success = False
        mock_resp.status_code = 503

        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_resp)

        dispatcher = WebhookDispatcher(client=mock_http_client)
        success = await dispatcher.dispatch(
            webhook=webhook_cfg,
            event_type="job.failed",
            job_id=job_id,
            data={"error": "service unavailable"},
        )

        assert success is False
        assert mock_http_client.post.call_count == 3  # 1 initial + 2 retries

        rec = dispatcher.list_deliveries()[0]
        assert rec.status == "exhausted"
        assert rec.attempts == 3
        assert rec.last_status_code == 503

    @pytest.mark.asyncio
    async def test_list_deliveries_filter_by_job_id_and_status(self):
        dispatcher = get_webhook_dispatcher()
        job1 = uuid4()
        job2 = uuid4()

        # Seed records directly
        rec1 = WebhookDeliveryRecord(
            delivery_id="del-1",
            job_id=job1,
            event_type="job.started",
            url="https://example.com/1",
            status="delivered",
            attempts=1,
            max_retries=3,
        )
        rec2 = WebhookDeliveryRecord(
            delivery_id="del-2",
            job_id=job1,
            event_type="job.completed",
            url="https://example.com/1",
            status="exhausted",
            attempts=4,
            max_retries=3,
        )
        rec3 = WebhookDeliveryRecord(
            delivery_id="del-3",
            job_id=job2,
            event_type="job.failed",
            url="https://example.com/2",
            status="failed",
            attempts=1,
            max_retries=3,
        )
        dispatcher._deliveries["del-1"] = rec1
        dispatcher._deliveries["del-2"] = rec2
        dispatcher._deliveries["del-3"] = rec3

        # Filter by job1
        job1_deliveries = dispatcher.list_deliveries(job_id=job1)
        assert len(job1_deliveries) == 2
        assert {d.delivery_id for d in job1_deliveries} == {"del-1", "del-2"}

        # Filter by status "exhausted"
        exhausted = dispatcher.list_deliveries(status="exhausted")
        assert len(exhausted) == 1
        assert exhausted[0].delivery_id == "del-2"

        # Count
        assert dispatcher.count_deliveries(job_id=job1) == 2
        assert dispatcher.count_deliveries(status="exhausted") == 1
        assert dispatcher.count_deliveries() == 3

    def test_delete_delivery_and_clear(self):
        dispatcher = get_webhook_dispatcher()
        rec = WebhookDeliveryRecord(
            delivery_id="to-delete",
            job_id=uuid4(),
            event_type="job.started",
            url="https://example.com",
            status="pending",
        )
        dispatcher._deliveries["to-delete"] = rec
        assert dispatcher.get_delivery("to-delete") is not None

        deleted = dispatcher.delete_delivery("to-delete")
        assert deleted is True
        assert dispatcher.get_delivery("to-delete") is None
        assert dispatcher.delete_delivery("nonexistent") is False


class TestWebhookRedrive:
    @pytest.mark.asyncio
    async def test_redrive_exhausted_delivery_success(self):
        dispatcher = get_webhook_dispatcher()
        job_id = uuid4()
        deliv_id = "exhausted-delivery-123"

        rec = WebhookDeliveryRecord(
            delivery_id=deliv_id,
            job_id=job_id,
            event_type="job.completed",
            url="https://example.com/webhook",
            status="exhausted",
            attempts=4,
            max_retries=3,
            last_status_code=500,
            last_error="Internal server error",
            payload={"data": {"result": "recovered"}},
        )
        dispatcher._deliveries[deliv_id] = rec

        mock_resp = MagicMock()
        mock_resp.is_success = True
        mock_resp.status_code = 200

        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_resp)
        dispatcher._client = mock_http_client

        redriven = await dispatcher.redrive_delivery(deliv_id)
        assert redriven is not None
        assert redriven.status == "delivered"
        assert redriven.last_status_code == 200
        assert redriven.last_error is None
        assert redriven.delivery_id == deliv_id

    @pytest.mark.asyncio
    async def test_redrive_nonexistent_delivery_returns_none(self):
        dispatcher = get_webhook_dispatcher()
        result = await dispatcher.redrive_delivery("unknown-delivery-id")
        assert result is None

    @pytest.mark.asyncio
    async def test_redrive_with_secret_override_verifies_signature(self):
        dispatcher = get_webhook_dispatcher()
        deliv_id = "deliv-sec-override"
        rec = WebhookDeliveryRecord(
            delivery_id=deliv_id,
            job_id=uuid4(),
            event_type="job.progress",
            url="https://example.com/webhook",
            status="failed",
            attempts=1,
            max_retries=1,
            payload={"data": {"pct": 50}},
        )
        dispatcher._deliveries[deliv_id] = rec

        sent_headers = {}

        async def fake_post(url, content, headers, timeout=None):
            nonlocal sent_headers
            sent_headers = headers
            mock_res = MagicMock()
            mock_res.is_success = True
            mock_res.status_code = 200
            return mock_res

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(side_effect=fake_post)
        dispatcher._client = mock_client

        redriven = await dispatcher.redrive_delivery(deliv_id, secret="new_override_secret")
        assert redriven.status == "delivered"
        assert "X-SEO-Signature" in sent_headers
        assert sent_headers["X-SEO-Signature"].startswith("sha256=")


class TestWebhookAPIEndpoints:
    def test_api_list_deliveries_empty(self, client):
        resp = client.get("/api/v1/webhooks/deliveries")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["deliveries"] == []

    def test_api_list_deliveries_with_data_and_pagination(self, client):
        dispatcher = get_webhook_dispatcher()
        job_id = uuid4()
        for i in range(5):
            rec = WebhookDeliveryRecord(
                delivery_id=f"deliv-page-{i}",
                job_id=job_id,
                event_type="job.started",
                url="https://example.com",
                status="delivered" if i % 2 == 0 else "exhausted",
                attempts=1,
            )
            dispatcher._deliveries[f"deliv-page-{i}"] = rec

        # Query all
        resp = client.get("/api/v1/webhooks/deliveries")
        assert resp.status_code == 200
        assert resp.json()["total"] == 5

        # Query pagination limit 2 offset 1
        resp = client.get("/api/v1/webhooks/deliveries?limit=2&offset=1")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["deliveries"]) == 2
        assert data["total"] == 5
        assert data["limit"] == 2
        assert data["offset"] == 1

        # Query filter status=exhausted
        resp = client.get("/api/v1/webhooks/deliveries?status=exhausted")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        for d in data["deliveries"]:
            assert d["status"] == "exhausted"

    def test_api_get_delivery_details(self, client):
        dispatcher = get_webhook_dispatcher()
        deliv_id = "test-delivery-id"
        rec = WebhookDeliveryRecord(
            delivery_id=deliv_id,
            job_id=uuid4(),
            event_type="job.completed",
            url="https://example.com/endpoint",
            status="delivered",
            attempts=1,
            last_status_code=200,
        )
        dispatcher._deliveries[deliv_id] = rec

        resp = client.get(f"/api/v1/webhooks/deliveries/{deliv_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["delivery_id"] == deliv_id
        assert data["status"] == "delivered"
        assert data["last_status_code"] == 200

    def test_api_get_delivery_not_found(self, client):
        resp = client.get("/api/v1/webhooks/deliveries/unknown-uuid-000")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"]

    def test_api_dlq_endpoint(self, client):
        dispatcher = get_webhook_dispatcher()
        # Seed 1 delivered and 2 exhausted
        dispatcher._deliveries["ok-1"] = WebhookDeliveryRecord(
            delivery_id="ok-1",
            job_id=uuid4(),
            event_type="job.started",
            url="https://example.com",
            status="delivered",
        )
        dispatcher._deliveries["dlq-1"] = WebhookDeliveryRecord(
            delivery_id="dlq-1",
            job_id=uuid4(),
            event_type="job.failed",
            url="https://example.com",
            status="exhausted",
        )
        dispatcher._deliveries["dlq-2"] = WebhookDeliveryRecord(
            delivery_id="dlq-2",
            job_id=uuid4(),
            event_type="job.completed",
            url="https://example.com",
            status="exhausted",
        )

        resp = client.get("/api/v1/webhooks/dlq")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        assert len(data["deliveries"]) == 2
        for d in data["deliveries"]:
            assert d["status"] == "exhausted"

    def test_api_redrive_endpoints(self, client):
        dispatcher = get_webhook_dispatcher()
        deliv_id = "dlq-redrive-me"
        dispatcher._deliveries[deliv_id] = WebhookDeliveryRecord(
            delivery_id=deliv_id,
            job_id=uuid4(),
            event_type="job.completed",
            url="https://example.com",
            status="exhausted",
            payload={"data": {"ok": True}},
        )

        mock_resp = MagicMock()
        mock_resp.is_success = True
        mock_resp.status_code = 200
        mock_http = AsyncMock()
        mock_http.post = AsyncMock(return_value=mock_resp)
        dispatcher._client = mock_http

        # Redrive via /deliveries/{id}/redrive
        resp = client.post(f"/api/v1/webhooks/deliveries/{deliv_id}/redrive")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["delivery_id"] == deliv_id
        assert data["delivery"]["status"] == "delivered"

        # Redrive via /dlq/{id}/redrive alias
        dispatcher._deliveries[deliv_id].status = "exhausted"
        resp2 = client.post(f"/api/v1/webhooks/dlq/{deliv_id}/redrive")
        assert resp2.status_code == 200
        assert resp2.json()["status"] == "success"

        # 404 for unknown delivery
        resp_404 = client.post("/api/v1/webhooks/deliveries/fake-id/redrive")
        assert resp_404.status_code == 404

    def test_api_delete_delivery_and_clear_all(self, client):
        dispatcher = get_webhook_dispatcher()
        deliv_id = "deliv-to-remove"
        dispatcher._deliveries[deliv_id] = WebhookDeliveryRecord(
            delivery_id=deliv_id,
            job_id=uuid4(),
            event_type="job.started",
            url="https://example.com",
            status="delivered",
        )

        # Delete single
        resp = client.delete(f"/api/v1/webhooks/deliveries/{deliv_id}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True
        assert dispatcher.get_delivery(deliv_id) is None

        # Delete 404
        resp_not_found = client.delete(f"/api/v1/webhooks/deliveries/{deliv_id}")
        assert resp_not_found.status_code == 404

        # Clear all
        dispatcher._deliveries["del1"] = WebhookDeliveryRecord(
            delivery_id="del1",
            job_id=uuid4(),
            event_type="job.started",
            url="https://example.com",
            status="delivered",
        )
        resp_clear = client.delete("/api/v1/webhooks/deliveries")
        assert resp_clear.status_code == 200
        assert resp_clear.json()["cleared"] is True
        assert len(dispatcher.list_deliveries()) == 0
