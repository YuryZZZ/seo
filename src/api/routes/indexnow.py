"""
FastAPI router for IndexNow Real-Time Search Engine Push Notification Dispatcher.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.indexnow_engine import IndexNowEngine
from src.api.schemas import (
    IndexNowEndpointsResponse,
    IndexNowKeyGenerateRequest,
    IndexNowKeyGenerateResponse,
    IndexNowSubmissionRequest,
    IndexNowSubmissionResponse,
)

logger = logging.getLogger(__name__)

indexnow_router = APIRouter(prefix="/api/v1/indexnow", tags=["IndexNow"])
router = indexnow_router


@indexnow_router.post(
    "/submit",
    response_model=IndexNowSubmissionResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit URLs for instant search engine indexing via IndexNow",
    description="Dispatches push notifications to participating search engines (Bing, Yandex, Naver, Seznam, IndexNow.org) for newly created, updated, or removed URLs.",
)
async def submit_urls(request: IndexNowSubmissionRequest) -> IndexNowSubmissionResponse:
    """Submit URLs to IndexNow protocol endpoints."""
    if any(not isinstance(u, str) or not u.strip() for u in (request.url_list or [])):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL list must not contain empty or whitespace-only entries.",
        )
    try:
        return IndexNowEngine.submit(request)
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("IndexNow submission validation error: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error during IndexNow submission: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to submit to IndexNow.",
        )


@indexnow_router.post(
    "/generate-key",
    response_model=IndexNowKeyGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate IndexNow API key and verification file instructions",
    description="Generates a cryptographically strong hex API key and step-by-step instructions for hosting the key verification artifact on the website root.",
)
async def generate_key(request: IndexNowKeyGenerateRequest) -> IndexNowKeyGenerateResponse:
    """Generate cryptographically secure IndexNow key and hosting metadata."""
    try:
        return IndexNowEngine.generate_verification_artifacts(
            host=request.host, key_length=request.key_length
        )
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("IndexNow key generation validation error: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error generating IndexNow key: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate IndexNow key.",
        )


@indexnow_router.get(
    "/endpoints",
    response_model=IndexNowEndpointsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve IndexNow participating endpoints and protocol specifications",
    description="Returns official IndexNow protocol version, participating search engine endpoints, batch limits, and HTTP status code reference guide.",
)
async def get_endpoints() -> IndexNowEndpointsResponse:
    """Retrieve official IndexNow endpoints and protocol reference."""
    try:
        return IndexNowEngine.get_specifications()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error retrieving IndexNow specifications: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve IndexNow specifications.",
        )
