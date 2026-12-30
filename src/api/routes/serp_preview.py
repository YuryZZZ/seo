"""FastAPI Router for SERP Snippet Preview, Pixel Truncation & Rich Result CTR Engine (TASK-103).

Exposes endpoints for generating desktop and mobile SERP previews, computing typographical
pixel widths using proportional Arial font metrics, generating high-CTR title variations,
and retrieving authoritative Google SERP display standards.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    PixelWidthRequest,
    PixelWidthResponse,
    SerpPreviewRequest,
    SerpPreviewResponse,
    SerpStandardsCatalogResponse,
    TitleOptimizeRequest,
    TitleOptimizeResponse,
)
from src.api.serp_preview_engine import SerpPreviewEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.SerpPreview")

router = APIRouter(
    prefix="/api/v1/serp-preview",
    tags=["SERP Snippet & Pixel Truncation"],
)

engine = SerpPreviewEngine()


@router.post(
    "/preview",
    response_model=SerpPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Simulate Google Desktop and Mobile SERP Previews",
    description=(
        "Simulates how a target page appears in Google search results across desktop and mobile viewports. "
        "Calculates exact proportional Arial pixel widths, detects truncation risks, formats rich result badges "
        "(stars, pricing, breadcrumbs, FAQs), and computes an empirical organic CTR score."
    ),
)
async def generate_serp_preview_endpoint(
    request: SerpPreviewRequest,
) -> SerpPreviewResponse:
    """Generate device-specific SERP snippet previews and CTR diagnostics."""
    try:
        if not request.title or not request.title.strip():
            raise ValueError("Title tag cannot be empty.")
        if not request.url or not request.url.strip():
            raise ValueError("URL cannot be empty.")

        return engine.generate_preview(request)
    except ValueError as e:
        logger.warning("Validation error in SERP preview: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error generating SERP preview: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate SERP preview.",
        )


@router.post(
    "/optimize-title",
    response_model=TitleOptimizeResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate High-CTR Title Variations Guaranteed Within Pixel Limits",
    description=(
        "Produces optimized title variations tailored to desktop (600px) and mobile (540px) boundaries. "
        "Applies front-loaded keyword placement, freshness brackets, listicle hooks, and mobile-safe trimming."
    ),
)
async def optimize_title_endpoint(
    request: TitleOptimizeRequest,
) -> TitleOptimizeResponse:
    """Generate compliant, high-CTR title variations."""
    try:
        if not request.title or not request.title.strip():
            raise ValueError("Title tag cannot be empty.")

        return engine.optimize_title(request)
    except ValueError as e:
        logger.warning("Validation error in title optimization: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error optimizing title: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to optimize title.",
        )


@router.post(
    "/pixel-width",
    response_model=PixelWidthResponse,
    status_code=status.HTTP_200_OK,
    summary="Compute Exact Typography Pixel Width for Text",
    description=(
        "Calculates the exact rendered pixel width of any arbitrary string using Google's standard "
        "Arial font metrics at either 20px (titles) or 14px (snippets)."
    ),
)
async def calculate_pixel_width_endpoint(
    request: PixelWidthRequest,
) -> PixelWidthResponse:
    """Compute typographical pixel measurement."""
    try:
        if not request.text:
            raise ValueError("Text string cannot be empty.")

        px = engine.calculate_pixel_width(request.text, font_size=request.font_size)
        char_count = len(request.text)
        avg_px = round(px / char_count, 2) if char_count > 0 else 0.0

        return PixelWidthResponse(
            text=request.text,
            font_size=request.font_size,
            pixel_width=px,
            character_count=char_count,
            average_pixels_per_char=avg_px,
        )
    except ValueError as e:
        logger.warning("Validation error in pixel measurement: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error measuring pixel width: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to measure pixel width.",
        )


@router.get(
    "/standards",
    response_model=SerpStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Authoritative Google SERP Display Benchmarks",
    description=(
        "Returns official pixel width boundaries for desktop and mobile, directory of high-performing "
        "CTR power words, negative penalty factors, and rich snippet format guidelines."
    ),
)
async def get_serp_standards_endpoint() -> SerpStandardsCatalogResponse:
    """Return SERP standards and benchmarks catalog."""
    try:
        return engine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving SERP standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve SERP standards.",
        )
