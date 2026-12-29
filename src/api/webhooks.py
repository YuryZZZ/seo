"""
Webhook notification engine for SEO/GEO Framework background jobs.

Provides HMAC SHA-256 payload signing, event subscription filtering,
asynchronous delivery with exponential backoff retries, and delivery tracking.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Union
from uuid import UUID, uuid4

import httpx

from src.api.schemas import WebhookConfig, WebhookDeliveryRecord, WebhookDeliveryStatus

logger = logging.getLogger("seo_api.webhooks")


def compute_signature(secret: str, payload_bytes: bytes) -> str:
    """Compute HMAC SHA-256 hex digest for payload using shared secret."""
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def verify_signature(secret: str, payload_bytes: bytes, signature_header: str) -> bool:
    """
    Verify incoming HMAC SHA-256 signature against expected payload.
    Supports either 'sha256=<hex>' or raw '<hex>' format.
    """
    if not secret or not signature_header:
        return False
    expected = compute_signature(secret, payload_bytes)
    provided = signature_header.replace("sha256=", "").strip()
    return hmac.compare_digest(expected, provided)


def is_event_subscribed(webhook: WebhookConfig, event_type: str) -> bool:
    """
    Check whether event_type matches subscription filter.
    Wildcard '*' matches everything. Matches both exact 'job.completed'
    and shortened 'completed' aliases.
    """
    if not webhook.events or "*" in webhook.events:
        return True
    if event_type in webhook.events:
        return True
    suffix = event_type.split(".", 1)[-1]
    return suffix in webhook.events


class WebhookDispatcher:
    """Asynchronous dispatcher responsible for sending signed webhook events with delivery audit ledger and DLQ."""

    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        self._client = client
        self._deliveries: Dict[str, WebhookDeliveryRecord] = {}

    async def dispatch(
        self,
        webhook: Optional[WebhookConfig] = None,
        event_type: str = "",
        job_id: Union[UUID, str] = "",
        data: Optional[Dict[str, Any]] = None,
        payload: Optional[Dict[str, Any]] = None,
        config: Optional[WebhookConfig] = None,
        delivery_id: Optional[str] = None,
    ) -> bool:
        """
        Deliver signed webhook payload with retry logic, delivery ledger, and DLQ tracking.
        Returns True on 2xx response, False upon exhaustion.
        """
        target_webhook = webhook or config
        if target_webhook is None:
            return False
        webhook = target_webhook

        if not is_event_subscribed(webhook, event_type):
            logger.debug(f"Event {event_type} skipped for webhook {webhook.url} (not subscribed)")
            return True

        if not delivery_id:
            delivery_id = str(uuid4())

        context_data = data if data is not None else (payload or {})
        out_payload = {
            "event": event_type,
            "delivery_id": delivery_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "job_id": str(job_id),
            "data": context_data,
            "payload": context_data,
        }
        payload_bytes = json.dumps(out_payload, default=str).encode("utf-8")

        parsed_job_id: Optional[UUID] = None
        if job_id:
            try:
                parsed_job_id = UUID(str(job_id))
            except (ValueError, TypeError):
                parsed_job_id = None

        if delivery_id in self._deliveries:
            record = self._deliveries[delivery_id]
            record.status = "pending"
            record.attempts = 0
            record.payload = out_payload
            record.updated_at = datetime.now(timezone.utc)
        else:
            record = WebhookDeliveryRecord(
                delivery_id=delivery_id,
                job_id=parsed_job_id,
                event_type=event_type,
                url=str(webhook.url),
                status="pending",
                attempts=0,
                max_retries=webhook.max_retries,
                payload=out_payload,
            )
            self._deliveries[delivery_id] = record

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "SEO-GEO-Framework-Webhook/1.0",
            "X-SEO-Event": event_type,
            "X-SEO-Delivery": delivery_id,
        }
        if webhook.secret:
            sig = compute_signature(webhook.secret, payload_bytes)
            headers["X-SEO-Signature"] = f"sha256={sig}"

        max_attempts = max(1, webhook.max_retries + 1)
        for attempt in range(max_attempts):
            record.attempts += 1
            record.updated_at = datetime.now(timezone.utc)
            try:
                if self._client is not None:
                    response = await self._client.post(
                        str(webhook.url),
                        content=payload_bytes,
                        headers=headers,
                        timeout=webhook.timeout_seconds,
                    )
                else:
                    async with httpx.AsyncClient(timeout=webhook.timeout_seconds) as client:
                        response = await client.post(
                            str(webhook.url),
                            content=payload_bytes,
                            headers=headers,
                        )

                record.last_status_code = response.status_code
                if response.is_success:
                    record.status = "delivered"
                    record.last_error = None
                    record.updated_at = datetime.now(timezone.utc)
                    logger.info(
                        f"Webhook delivered: event={event_type} delivery={delivery_id} status={response.status_code}"
                    )
                    return True

                if 400 <= response.status_code < 500 and response.status_code != 429:
                    record.status = "failed"
                    record.last_error = f"Client error HTTP {response.status_code}"
                    record.updated_at = datetime.now(timezone.utc)
                    logger.warning(
                        f"Webhook delivery rejected with client error {response.status_code} for {webhook.url} - aborting retries"
                    )
                    return False

                record.last_error = f"HTTP {response.status_code}"
                logger.warning(
                    f"Webhook delivery attempt {attempt + 1}/{max_attempts} to {webhook.url} returned status {response.status_code}"
                )
            except Exception as exc:
                record.last_error = str(exc)
                logger.warning(
                    f"Webhook delivery attempt {attempt + 1}/{max_attempts} to {webhook.url} failed: {exc}"
                )

            if attempt < max_attempts - 1:
                backoff = min(0.05 * (2 ** attempt), 1.0)
                await asyncio.sleep(backoff)

        record.status = "exhausted"
        record.updated_at = datetime.now(timezone.utc)
        return False

    def dispatch_background(
        self,
        webhook: Optional[WebhookConfig],
        event_type: str,
        job_id: Union[UUID, str],
        data: Optional[Dict[str, Any]] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Optional[asyncio.Task[bool]]:
        """Dispatch webhook asynchronously without blocking current execution."""
        if webhook is None:
            return None
        context_data = data if data is not None else (payload or {})
        return asyncio.create_task(self.dispatch(webhook, event_type, job_id, context_data))

    def get_delivery(self, delivery_id: str) -> Optional[WebhookDeliveryRecord]:
        """Retrieve delivery audit record by delivery_id."""
        return self._deliveries.get(delivery_id)

    def list_deliveries(
        self,
        job_id: Optional[Union[UUID, str]] = None,
        status: Optional[WebhookDeliveryStatus] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[WebhookDeliveryRecord]:
        """List delivery audit records with optional filtering by job_id and status."""
        items = list(self._deliveries.values())
        if job_id is not None:
            target_jid = str(job_id)
            items = [item for item in items if str(item.job_id) == target_jid]
        if status is not None:
            items = [item for item in items if item.status == status]
        items.sort(key=lambda d: d.created_at, reverse=True)
        return items[offset : offset + limit]

    def count_deliveries(
        self,
        job_id: Optional[Union[UUID, str]] = None,
        status: Optional[WebhookDeliveryStatus] = None,
    ) -> int:
        """Count total deliveries matching query criteria."""
        items = list(self._deliveries.values())
        if job_id is not None:
            target_jid = str(job_id)
            items = [item for item in items if str(item.job_id) == target_jid]
        if status is not None:
            items = [item for item in items if item.status == status]
        return len(items)

    def clear_deliveries(self) -> None:
        """Clear delivery audit ledger (useful for testing)."""
        self._deliveries.clear()

    def delete_delivery(self, delivery_id: str) -> bool:
        """Delete delivery audit record by delivery_id from ledger."""
        if delivery_id in self._deliveries:
            del self._deliveries[delivery_id]
            return True
        return False


    async def redrive_delivery(
        self,
        delivery_id: str,
        webhook: Optional[WebhookConfig] = None,
        secret: Optional[str] = None,
    ) -> Optional[WebhookDeliveryRecord]:
        """
        Redrive a failed or dead-lettered (exhausted) webhook delivery.
        Returns the updated WebhookDeliveryRecord or None if delivery_id is unknown.
        """
        record = self.get_delivery(delivery_id)
        if record is None:
            return None

        target_webhook = webhook
        if target_webhook is None:
            target_webhook = WebhookConfig(
                url=record.url,
                secret=secret,
                max_retries=record.max_retries,
            )

        context_data = record.payload.get("data") or record.payload.get("payload") or {}
        await self.dispatch(
            webhook=target_webhook,
            event_type=record.event_type,
            job_id=record.job_id or "",
            data=context_data,
            delivery_id=delivery_id,
        )
        return record


_global_dispatcher: Optional[WebhookDispatcher] = None


def get_webhook_dispatcher() -> WebhookDispatcher:
    """Retrieve or create singleton WebhookDispatcher."""
    global _global_dispatcher
    if _global_dispatcher is None:
        _global_dispatcher = WebhookDispatcher()
    return _global_dispatcher


def set_webhook_dispatcher(dispatcher: Optional[WebhookDispatcher]) -> None:
    """Override singleton dispatcher for testing."""
    global _global_dispatcher
    _global_dispatcher = dispatcher

