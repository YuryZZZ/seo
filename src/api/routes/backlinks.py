"""FastAPI routes for Backlink Toxicity, Anchor Diversity & Disavow Generator (TASK-093)."""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.backlink_toxicity_engine import BacklinkToxicityEngine
from src.api.schemas import (
    BacklinkAuditRequest,
    BacklinkAuditResponse,
    BacklinkPatternCatalogResponse,
    DisavowGenerateRequest,
    DisavowGenerateResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/backlinks",
    tags=["Backlinks & Toxicity Engine"],
)


@router.post(
    "/audit",
    response_model=BacklinkAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit backlink profile for toxicity, anchor clustering, and link farm patterns",
)
def audit_backlink_profile(request: BacklinkAuditRequest) -> BacklinkAuditResponse:
    """Analyze inbound backlinks to determine toxicity health score, anchor distributions, and disavow recommendations."""
    if not request.domain or not request.domain.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Domain must not be empty.",
        )

    try:
        return BacklinkToxicityEngine.audit_backlinks(request)
    except ValueError as e:
        logger.warning("Validation error during backlink audit: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error during backlink audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit backlink profile.",
        )


@router.post(
    "/generate-disavow",
    response_model=DisavowGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate RFC-compliant Google Search Console disavow.txt file",
)
def generate_disavow_file(request: DisavowGenerateRequest) -> DisavowGenerateResponse:
    """Format and generate a disavow.txt file conforming to Google Search Console requirements."""
    if not request.domain or not request.domain.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target domain must not be empty.",
        )

    if not request.disavow_domains and not request.disavow_urls:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one domain or URL must be provided to disavow.",
        )

    try:
        return BacklinkToxicityEngine.generate_disavow_file(request)
    except ValueError as e:
        logger.warning("Validation error during disavow generation: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error generating disavow file: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate disavow file.",
        )


@router.get(
    "/toxic-patterns",
    response_model=BacklinkPatternCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get reference catalog of high-risk TLDs, toxic anchor patterns, and safety thresholds",
)
def get_toxic_patterns_catalog() -> BacklinkPatternCatalogResponse:
    """Retrieve catalog of spam TLDs, negative SEO keyword patterns, and anchor diversity benchmarks."""
    try:
        return BacklinkToxicityEngine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error retrieving backlink patterns catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch backlink pattern catalog.",
        )
