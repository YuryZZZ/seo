"""API routes for Mobile-First Indexing & Viewport Parity Engine (TASK-098)."""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.mobile_parity_engine import MobileParityEngine
from src.api.schemas import (
    MobileAuditRequest,
    MobileAuditResponse,
    MobileFixRequest,
    MobileFixResponse,
    MobileParityRequest,
    MobileParityResponse,
    MobileStandardsResponse,
)

logger = logging.getLogger(__name__)

mobile_router = APIRouter(
    prefix="/api/v1/mobile",
    tags=["Mobile-First Indexing & Viewport Parity"],
)
router = mobile_router


@mobile_router.post(
    "/audit",
    response_model=MobileAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit mobile HTML ergonomics and desktop parity",
    description=(
        "Evaluates viewport configuration, touch targets, intrusive overlays, "
        "responsive media/tables, and optional desktop-to-mobile parity."
    ),
)
async def audit_mobile_page(request: MobileAuditRequest) -> MobileAuditResponse:
    """Evaluate mobile HTML usability and parity."""
    try:
        return MobileParityEngine.audit(request)
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Validation error in mobile audit: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error in mobile audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit mobile page.",
        )


@mobile_router.post(
    "/audit-parity",
    response_model=MobileParityResponse,
    status_code=status.HTTP_200_OK,
    summary="Direct parity audit between desktop and mobile HTML versions",
    description=(
        "Compares textual word count, heading structures, Schema.org JSON-LD blocks, "
        "internal links, and metadata between viewports."
    ),
)
async def audit_mobile_parity(request: MobileParityRequest) -> MobileParityResponse:
    """Compare desktop vs mobile HTML for parity violations."""
    try:
        return MobileParityEngine.audit_parity_endpoint(request)
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Validation error in parity audit: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error in parity audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit viewport parity.",
        )


@mobile_router.post(
    "/generate-fixes",
    response_model=MobileFixResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate production-ready viewport meta tag and responsive CSS rules",
    description=(
        "Provides drop-in HTML viewport configuration and CSS stylesheets for "
        "48px touch targets, fluid media, and responsive table scrolling."
    ),
)
async def generate_mobile_fixes(request: MobileFixRequest) -> MobileFixResponse:
    """Generate responsive design fix snippets."""
    try:
        return MobileParityEngine.generate_fixes(request)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error generating mobile fixes: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate mobile fixes.",
        )


@mobile_router.get(
    "/standards",
    response_model=MobileStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Google Mobile-First Indexing and WCAG 2.1 touch benchmarks",
    description=(
        "Provides authoritative reference standards for viewport meta directives, "
        "touch target guidelines, parity checklists, and anti-patterns."
    ),
)
async def get_mobile_standards() -> MobileStandardsResponse:
    """Return mobile standards catalog."""
    try:
        return MobileParityEngine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving mobile standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve mobile standards.",
        )
