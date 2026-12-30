"""
FastAPI router for Core Web Vitals (CWV) & Real-User Experience (CrUX) Diagnostic API.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.cwv_engine import CWVEngine
from src.api.schemas import (
    CWVDiagnosticRequest,
    CWVDiagnosticResponse,
    CWVThresholdsResponse,
)

logger = logging.getLogger(__name__)

cwv_router = APIRouter(prefix="/api/v1/cwv", tags=["Core Web Vitals"])
router = cwv_router


@cwv_router.post(
    "/diagnose",
    response_model=CWVDiagnosticResponse,
    status_code=status.HTTP_200_OK,
    summary="Diagnose Core Web Vitals and Real-User Experience (CrUX) metrics",
    description="Evaluates LCP, INP, CLS, FCP, TTFB against Google 2025/2026 thresholds, computes pass/fail status, and identifies code remediations.",
)
async def diagnose_cwv(request: CWVDiagnosticRequest) -> CWVDiagnosticResponse:
    """Diagnose Core Web Vitals and identify performance bottlenecks."""
    try:
        return CWVEngine.diagnose(request)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error diagnosing Core Web Vitals: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to diagnose Core Web Vitals.",
        )


@cwv_router.get(
    "/thresholds",
    response_model=CWVThresholdsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve official Google CrUX metric thresholds and pass criteria",
    description="Returns official LCP, INP, CLS, FCP, and TTFB threshold boundaries, weights, and Google Page Experience pass criteria.",
)
async def get_cwv_thresholds() -> CWVThresholdsResponse:
    """Retrieve Google Core Web Vitals thresholds and scoring weights."""
    try:
        return CWVEngine.get_thresholds()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving CWV thresholds: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve CWV thresholds.",
        )
