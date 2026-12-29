"""FastAPI router for Multi-Region CDN Edge Caching, Stale-While-Revalidate & HTTP Header Security.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.cdn_engine import CdnEngine
from src.api.schemas import (
    CdnAuditRequest,
    CdnAuditResponse,
    CdnBatchAuditRequest,
    CdnBatchAuditResponse,
    CdnRuleGenerateRequest,
    CdnRuleGenerateResponse,
    CdnStandardsCatalogResponse,
)

logger = logging.getLogger(__name__)

cdn_router = APIRouter(prefix="/api/v1/cdn", tags=["CDN & Edge Caching"])
router = cdn_router


@cdn_router.post(
    "/audit",
    response_model=CdnAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit single resource edge caching, conditional validation, and security headers",
    description="Decomposes Cache-Control directives, checks ETag/Last-Modified 304 revalidation, and evaluates HSTS, nosniff, and CSP security posture.",
)
async def audit_resource(request: CdnAuditRequest) -> CdnAuditResponse:
    """Audit single URL HTTP response headers."""
    try:
        return CdnEngine.audit_resource(
            url=request.url,
            resource_type=request.resource_type,
            headers=request.headers,
            status_code=request.status_code,
        )
    except ValueError as ve:
        logger.warning(f"Validation error in CDN audit: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error in CDN audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to audit CDN headers: {str(e)}",
        )


@cdn_router.post(
    "/audit-batch",
    response_model=CdnBatchAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Batch audit site resources for systemic edge caching efficiency",
    description="Evaluates multiple URLs across HTML, static assets, media, and APIs to synthesize site-wide caching efficiency and critical blockers.",
)
async def audit_batch(request: CdnBatchAuditRequest) -> CdnBatchAuditResponse:
    """Batch audit multiple resources for CDN caching health."""
    try:
        return CdnEngine.audit_batch(items=request.items)
    except ValueError as ve:
        logger.warning(f"Validation error in CDN batch audit: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error in CDN batch audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to execute CDN batch audit: {str(e)}",
        )


@cdn_router.post(
    "/generate-rules",
    response_model=CdnRuleGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate production-ready edge caching rules for Nginx, Apache, Cloudflare, and Next.js",
    description="Produces ready-to-deploy configuration code blocks enforcing optimal TTLs, stale-while-revalidate, and essential security headers.",
)
async def generate_rules(request: CdnRuleGenerateRequest) -> CdnRuleGenerateResponse:
    """Generate server and CDN edge cache configuration snippets."""
    try:
        return CdnEngine.generate_rules(request)
    except ValueError as ve:
        logger.warning(f"Validation error in rule generation: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error in rule generation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate CDN rules: {str(e)}",
        )


@cdn_router.get(
    "/standards",
    response_model=CdnStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authoritative CDN edge caching standards catalog",
    description="Returns recommended TTL matrix by resource type, 304 conditional request guidance, security header baselines, and anti-patterns.",
)
async def get_standards() -> CdnStandardsCatalogResponse:
    """Retrieve catalog of edge caching standards and best practices."""
    try:
        return CdnEngine.get_standards()
    except Exception as e:
        logger.error(f"Failed to retrieve CDN standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve CDN standards: {str(e)}",
        )
