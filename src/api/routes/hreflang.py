"""
FastAPI router for Hreflang & International Multi-Regional SEO Architecture Engine.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.hreflang_engine import HreflangEngine
from src.api.schemas import (
    HreflangAuditRequest,
    HreflangAuditResponse,
    HreflangCatalogResponse,
    HreflangGenerateRequest,
    HreflangGenerateResponse,
)

logger = logging.getLogger(__name__)

hreflang_router = APIRouter(prefix="/api/v1/hreflang", tags=["Hreflang & International SEO"])
router = hreflang_router


@hreflang_router.post(
    "/audit",
    response_model=HreflangAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit an international hreflang URL cluster",
    description="Validates ISO 639-1 language codes, ISO 3166-1 country codes, bidirectional reciprocal return links, self-references, canonical consistency, and x-default fallbacks.",
)
async def audit_cluster(request: HreflangAuditRequest) -> HreflangAuditResponse:
    """Audit international hreflang cluster for syntax, reciprocity, and canonical conflicts."""
    try:
        return HreflangEngine.audit_cluster(request)
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Hreflang cluster audit validation error: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error during hreflang audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit hreflang cluster.",
        )


@hreflang_router.post(
    "/generate",
    response_model=HreflangGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate multi-format hreflang alternate tags",
    description="Generates production-ready snippets in HTML link tags, HTTP Link headers, and XML Sitemap extension syntax.",
)
async def generate_tags(request: HreflangGenerateRequest) -> HreflangGenerateResponse:
    """Generate multi-format hreflang alternate tags."""
    try:
        return HreflangEngine.generate_tags(request)
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Hreflang tag generation validation error: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error generating hreflang tags: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate hreflang tags.",
        )


@hreflang_router.get(
    "/catalog",
    response_model=HreflangCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve reference catalog of ISO languages, regions, and common corrections",
    description="Returns recognized ISO 639-1 language codes, ISO 3166-1 alpha-2 region codes, and common mistaken code corrections.",
)
async def get_catalog() -> HreflangCatalogResponse:
    """Retrieve recognized ISO language and region codes reference catalog."""
    try:
        return HreflangEngine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error retrieving hreflang catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve hreflang catalog.",
        )
