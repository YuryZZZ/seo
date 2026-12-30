"""FastAPI Router for XML Sitemap Index & Multi-Type Extension Deep Audit (TASK-107).

Exposes endpoints for parsing Sitemaps 0.9 and Google extensions (Image, Video, News,
Hreflang), reconciling canonical and crawl budget parity, generating valid XML sitemaps,
and retrieving authoritative reference standards.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    SitemapAuditGenerateRequest,
    SitemapAuditGenerateResponse,
    SitemapParityAuditRequest,
    SitemapParityAuditResponse,
    SitemapParseRequest,
    SitemapParseResponse,
    SitemapStandardsResponse,
)
from src.api.sitemap_engine import SitemapEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.Sitemap")

router = APIRouter(
    prefix="/api/v1/sitemap",
    tags=["XML Sitemap & Extension Audit"],
)

engine = SitemapEngine()


@router.post(
    "/parse",
    response_model=SitemapParseResponse,
    status_code=status.HTTP_200_OK,
    summary="Parse and Validate XML Sitemap or Sitemap Index",
    description=(
        "Parses XML sitemaps (<urlset> or <sitemapindex>), validates Sitemaps 0.9 protocol constraints "
        "(50,000 URL limit, 50MB file size, W3C Datetime), extracts Google Image, Video, News, and "
        "XHTML hreflang extensions, and calculates an overall sitemap health score."
    ),
)
async def parse_sitemap_endpoint(
    request: SitemapParseRequest,
) -> SitemapParseResponse:
    """Parse and audit an XML sitemap or sitemap index document."""
    try:
        if not request.xml_content or not request.xml_content.strip():
            raise ValueError("Sitemap XML content cannot be empty.")

        return engine.parse_sitemap(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in sitemap parse request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error parsing sitemap: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error parsing sitemap.",
        )


@router.post(
    "/audit-parity",
    response_model=SitemapParityAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Reconcile Sitemap URLs with Crawled Page Status and Canonical Directives",
    description=(
        "Cross-references sitemap URLs against crawled page response codes and canonical targets. "
        "Detects non-200 URLs, canonical mismatches, noindex directives, robots.txt blocks, duplicate "
        "URLs, and orphan canonical pages missing from the sitemap."
    ),
)
async def audit_parity_endpoint(
    request: SitemapParityAuditRequest,
) -> SitemapParityAuditResponse:
    """Audit canonical and crawl budget parity for sitemap URLs."""
    try:
        if not request.sitemap_urls:
            raise ValueError("sitemap_urls list cannot be empty.")
        if not request.crawled_pages:
            raise ValueError("crawled_pages list cannot be empty.")

        return engine.audit_parity(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in sitemap parity request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error auditing sitemap parity: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error auditing sitemap parity.",
        )


@router.post(
    "/generate",
    response_model=SitemapAuditGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Valid Standards-Compliant XML Sitemap or Sitemap Index",
    description=(
        "Serializes clean, validated XML sitemaps with correct XML namespace declarations, "
        "entity escaping, Google extensions, gzip compression recommendations, and robots.txt directives."
    ),
)
async def generate_sitemap_endpoint(
    request: SitemapAuditGenerateRequest,
) -> SitemapAuditGenerateResponse:
    """Generate XML sitemap or sitemap index with full extension support."""
    try:
        if request.is_index:
            if not request.sitemaps:
                raise ValueError("sitemaps list cannot be empty when is_index=True.")
        else:
            if not request.urls:
                raise ValueError("urls list cannot be empty when is_index=False.")

        return engine.generate_sitemap(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in sitemap generate request: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error generating sitemap: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error generating sitemap.",
        )


@router.get(
    "/standards",
    response_model=SitemapStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Sitemaps 0.9 and Google Extension Reference Standards",
    description=(
        "Returns authoritative specifications for Sitemaps Protocol 0.9, Google Image/Video/News "
        "extensions, W3C Datetime formats, and crawl budget hygiene rules."
    ),
)
async def get_standards_endpoint() -> SitemapStandardsResponse:
    """Retrieve authoritative sitemap protocol specifications and extension schemas."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving sitemap standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error retrieving sitemap standards.",
        )
