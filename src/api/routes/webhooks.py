"""
Webhook Delivery Management & Dead-Letter Queue (DLQ) API routes.
"""

from typing import Optional, Union
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from src.api.schemas import (
    ErrorResponse,
    WebhookConfig,
    WebhookDeliveryListResponse,
    WebhookDeliveryRecord,
    WebhookDeliveryStatus,
    WebhookRedriveResponse,
)
from src.api.webhooks import WebhookURLError, get_webhook_dispatcher, validate_webhook_url

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


class WebhookRedriveRequest(BaseModel):
    """Optional JSON body for redriving a webhook delivery without leaking secrets in query strings."""

    model_config = ConfigDict(extra="forbid")
    secret: Optional[str] = Field(
        default=None,
        description="Optional override shared secret for HMAC SHA-256 signature",
    )


def _reject_query_secret(request: Request) -> None:
    """Reject 'secret' supplied in URL query parameters to prevent secret leakage into access/proxy logs."""
    if any(key.lower() == "secret" for key in request.query_params.keys()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Passing 'secret' in the URL query string is not allowed because URLs are logged "
                "by proxies and servers. Pass it via the JSON request body ({\"secret\": \"...\"}) "
                "or the 'X-Webhook-Secret' request header instead."
            ),
        )


@router.get(
    "/deliveries",
    response_model=WebhookDeliveryListResponse,
    summary="List webhook deliveries and dead-letter records",
    responses={
        200: {"description": "List of webhook delivery audit records"},
    },
)
async def list_webhook_deliveries(
    job_id: Optional[Union[UUID, str]] = Query(None, description="Filter deliveries by associated job ID"),
    delivery_status: Optional[WebhookDeliveryStatus] = Query(None, alias="status", description="Filter deliveries by status (pending, delivered, failed, exhausted)"),
    limit: int = Query(50, ge=1, le=200, description="Max delivery records to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
) -> WebhookDeliveryListResponse:
    dispatcher = get_webhook_dispatcher()
    deliveries = dispatcher.list_deliveries(
        job_id=job_id,
        status=delivery_status,
        limit=limit,
        offset=offset,
    )
    total = dispatcher.count_deliveries(job_id=job_id, status=delivery_status)
    return WebhookDeliveryListResponse(
        deliveries=deliveries,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/deliveries/{delivery_id}",
    response_model=WebhookDeliveryRecord,
    summary="Get webhook delivery audit details",
    responses={
        200: {"description": "Webhook delivery details"},
        404: {"model": ErrorResponse, "description": "Delivery ID not found"},
    },
)
async def get_webhook_delivery(delivery_id: str) -> WebhookDeliveryRecord:
    dispatcher = get_webhook_dispatcher()
    record = dispatcher.get_delivery(delivery_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Webhook delivery '{delivery_id}' not found",
        )
    return record


@router.post(
    "/deliveries/{delivery_id}/redrive",
    response_model=WebhookRedriveResponse,
    summary="Redrive failed or dead-lettered webhook delivery",
    responses={
        200: {"description": "Webhook delivery redriven successfully"},
        400: {
            "model": ErrorResponse,
            "description": "Secret passed in URL query string or target webhook URL blocked by SSRF policy",
        },
        404: {"model": ErrorResponse, "description": "Delivery ID not found"},
    },
)
async def redrive_webhook_delivery(
    delivery_id: str,
    request: Request,
    payload: Optional[WebhookRedriveRequest] = Body(default=None),
    x_webhook_secret: Optional[str] = Header(
        default=None,
        alias="X-Webhook-Secret",
        description="Optional override shared secret for HMAC SHA-256 signature",
    ),
) -> WebhookRedriveResponse:
    _reject_query_secret(request)
    body_secret = payload.secret if payload is not None else None
    effective_secret = body_secret if body_secret is not None else x_webhook_secret

    dispatcher = get_webhook_dispatcher()
    existing = dispatcher.get_delivery(delivery_id)
    if existing is not None:
        try:
            validate_webhook_url(existing.url)
        except WebhookURLError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Webhook redrive blocked by URL security policy: {exc}",
            ) from exc

    record = await dispatcher.redrive_delivery(
        delivery_id=delivery_id,
        secret=effective_secret,
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Webhook delivery '{delivery_id}' not found",
        )
    return WebhookRedriveResponse(
        status="success" if record.status == "delivered" else "failed",
        delivery_id=delivery_id,
        message=f"Delivery redrive completed with status: {record.status}",
        delivery=record,
    )


@router.get(
    "/dlq",
    response_model=WebhookDeliveryListResponse,
    summary="List dead-lettered / exhausted webhook deliveries",
    responses={
        200: {"description": "List of dead-lettered webhook delivery records"},
    },
)
async def list_webhook_dlq(
    job_id: Optional[Union[UUID, str]] = Query(None, description="Filter DLQ by associated job ID"),
    limit: int = Query(50, ge=1, le=200, description="Max dead-letter records to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
) -> WebhookDeliveryListResponse:
    dispatcher = get_webhook_dispatcher()
    deliveries = dispatcher.list_deliveries(
        job_id=job_id,
        status="exhausted",
        limit=limit,
        offset=offset,
    )
    total = dispatcher.count_deliveries(job_id=job_id, status="exhausted")
    return WebhookDeliveryListResponse(
        deliveries=deliveries,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/dlq/{delivery_id}/redrive",
    response_model=WebhookRedriveResponse,
    summary="Redrive dead-lettered webhook delivery from DLQ",
    responses={
        200: {"description": "Webhook delivery redriven successfully"},
        400: {
            "model": ErrorResponse,
            "description": "Secret passed in URL query string or target webhook URL blocked by SSRF policy",
        },
        404: {"model": ErrorResponse, "description": "Delivery ID not found"},
    },
)
async def redrive_webhook_dlq_delivery(
    delivery_id: str,
    request: Request,
    payload: Optional[WebhookRedriveRequest] = Body(default=None),
    x_webhook_secret: Optional[str] = Header(
        default=None,
        alias="X-Webhook-Secret",
        description="Optional override shared secret for HMAC SHA-256 signature",
    ),
) -> WebhookRedriveResponse:
    return await redrive_webhook_delivery(
        delivery_id=delivery_id,
        request=request,
        payload=payload,
        x_webhook_secret=x_webhook_secret,
    )


@router.delete(
    "/deliveries/{delivery_id}",
    summary="Delete webhook delivery record from ledger",
    responses={
        200: {"description": "Webhook delivery removed successfully"},
        404: {"model": ErrorResponse, "description": "Delivery ID not found"},
    },
)
async def delete_webhook_delivery(delivery_id: str) -> dict:
    dispatcher = get_webhook_dispatcher()
    record = dispatcher.get_delivery(delivery_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Webhook delivery '{delivery_id}' not found",
        )
    dispatcher.delete_delivery(delivery_id)
    return {"status": "success", "deleted": True, "delivery_id": delivery_id}


@router.delete(
    "/deliveries",
    summary="Clear all webhook delivery records from ledger",
    responses={
        200: {"description": "Webhook ledger cleared"},
    },
)
async def clear_webhook_deliveries() -> dict:
    dispatcher = get_webhook_dispatcher()
    dispatcher.clear_deliveries()
    return {"status": "success", "cleared": True}

