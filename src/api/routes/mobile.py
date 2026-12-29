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
    except ValueError as ve:
        logger.warning(f"Validation error in mobile audit: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error in mobile audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to audit mobile page: {str(e)}",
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
    except ValueError as ve:
        logger.warning(f"Validation error in parity audit: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error(f"Unexpected error in parity audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to audit viewport parity: {str(e)}",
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
    except Exception as e:
        logger.error(f"Error generating mobile fixes: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate mobile fixes: {str(e)}",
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
    except Exception as e:
        logger.error(f"Error retrieving mobile standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve mobile standards: {str(e)}",
        )
