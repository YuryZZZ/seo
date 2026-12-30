"""
Competitor Content Gap & Topical Authority API Routes.
Part of the Enterprise SEO/GEO Platform (TASK-112).
Reference: docs/PROJECT_SPEC.md Section 5 (#5 Competitor Gap Analysis).
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.content_gap_engine import ContentGapEngine
from src.api.schemas import (
    ContentGapAuditRequest,
    ContentGapAuditResponse,
    ContentGapStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.ContentGap")

content_gap_router = APIRouter(prefix="/api/v1/content-gap", tags=["Competitor Content Gap"])


@content_gap_router.post(
    "/audit",
    response_model=ContentGapAuditResponse,
    summary="Audit competitor semantic content gaps and keyword deficits",
    description=(
        "Compares candidate target content against top-ranking competitor documents, "
        "detecting missing critical topics, keyword deficits, question gaps, and structural discrepancies."
    ),
)
async def audit_content_gaps_endpoint(request: ContentGapAuditRequest) -> ContentGapAuditResponse:
    """Execute competitor semantic content gap and topical authority audit."""
    try:
        return ContentGapEngine.audit_content_gaps(request)
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Content gap audit failed: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Content gap audit failed.",
        )


@content_gap_router.get(
    "/standards",
    response_model=ContentGapStandardsResponse,
    summary="Retrieve competitor gap analysis benchmarks & taxonomy",
    description=(
        "Exposes authoritative guidelines for semantic content gap evaluation, "
        "consensus thresholds, and Google topical authority principles."
    ),
)
async def get_standards_endpoint() -> ContentGapStandardsResponse:
    """Return authoritative competitor content gap standards."""
    try:
        return ContentGapEngine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to retrieve content gap standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve standards.",
        )
