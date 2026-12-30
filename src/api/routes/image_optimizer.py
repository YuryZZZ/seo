"""FastAPI Router for Next-Gen Image Optimization, Responsive Breakpoints & CLS Engine (TASK-108).

Exposes endpoints for auditing visual media performance, modern format (AVIF/WebP) payload projection,
Cumulative Layout Shift (CLS) unsized media risk attribution, Largest Contentful Paint (LCP) priority loading heuristics,
responsive <picture> markup generation, server-side content negotiation rules, and authoritative standards.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.image_optimizer_engine import ImageOptimizerEngine
from src.api.schemas import (
    ImageAuditRequest,
    ImageAuditResponse,
    ImageServerRulesRequest,
    ImageServerRulesResponse,
    ImageStandardsResponse,
    ResponsiveMarkupRequest,
    ResponsiveMarkupResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.ImageOptimizer")

router = APIRouter(
    prefix="/api/v1/image-optimizer",
    tags=["Image Optimizer & CLS Engine"],
)

engine = ImageOptimizerEngine()


@router.post(
    "/audit",
    response_model=ImageAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Page Visual Media Performance, Layout Shift & LCP",
    description=(
        "Evaluates image collection for legacy format payload waste (JPEG/PNG/GIF), "
        "Cumulative Layout Shift (CLS) unsized media vulnerability, LCP hero loading anti-patterns "
        "(loading='lazy' on hero, missing fetchpriority='high'), and accessibility alt text defects."
    ),
)
async def audit_images_endpoint(request: ImageAuditRequest) -> ImageAuditResponse:
    """Audit visual media collection for Core Web Vitals, format optimization, and SEO hygiene."""
    try:
        if not request.page_url or not request.page_url.strip():
            raise ValueError("page_url cannot be empty.")

        return engine.audit_images(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in image audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error in image audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error processing image audit.",
        )


@router.post(
    "/generate-markup",
    response_model=ResponsiveMarkupResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Modern Responsive <picture> Markup & Preload Tags",
    description=(
        "Synthesizes HTML5 <picture> element containing modern AVIF and WebP <source> tags, "
        "responsive srcset breakpoints, dimensions, CSS aspect-ratio, and preload link tags for hero images."
    ),
)
async def generate_responsive_markup_endpoint(
    request: ResponsiveMarkupRequest,
) -> ResponsiveMarkupResponse:
    """Generate responsive picture markup with AVIF and WebP sources."""
    try:
        if not request.src or not request.src.strip():
            raise ValueError("src URL cannot be empty.")
        if request.width <= 0 or request.height <= 0:
            raise ValueError("Width and height must be positive integers.")

        return engine.generate_responsive_markup(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in responsive markup generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error generating responsive markup: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error generating responsive markup.",
        )


@router.post(
    "/generate-rules",
    response_model=ImageServerRulesResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Server Content Negotiation Rules for AVIF and WebP",
    description=(
        "Generates Nginx, Apache, or Cloudflare Workers rules to automatically serve "
        "AVIF or WebP counterparts based on the client's HTTP Accept header."
    ),
)
async def generate_server_rules_endpoint(
    request: ImageServerRulesRequest,
) -> ImageServerRulesResponse:
    """Generate server-level content negotiation configuration for modern image formats."""
    try:
        if not request.server_type or not request.server_type.strip():
            raise ValueError("server_type cannot be empty.")

        valid_servers = {"nginx", "apache", "cloudflare"}
        if request.server_type.strip().lower() not in valid_servers:
            raise ValueError(f"Invalid server_type '{request.server_type}'. Supported: {sorted(list(valid_servers))}")

        return engine.generate_server_rules(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in server rules generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error generating server rules: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error generating server rules.",
        )


@router.get(
    "/standards",
    response_model=ImageStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Authoritative Image Optimization Standards & CWV Benchmarks",
    description="Returns Core Web Vitals LCP and CLS thresholds, format compression ratios, and image SEO specifications.",
)
async def get_standards_endpoint() -> ImageStandardsResponse:
    """Retrieve authoritative benchmarks and guidelines for image optimization."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error retrieving image standards.",
        )
