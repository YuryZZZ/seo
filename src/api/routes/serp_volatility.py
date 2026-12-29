"""FastAPI routes for SERP Volatility, Algorithm Fluctuation & Rank Anomaly Engine (TASK-092)."""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    SerpVolatilityAnalyzeRequest,
    SerpVolatilityAnalyzeResponse,
    SerpVolatilityThresholdsResponse,
)
from src.api.serp_volatility_engine import SerpVolatilityEngine

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/serp-volatility",
    tags=["SERP Volatility & Algorithm Fluctuations"],
)


@router.post(
    "/analyze",
    response_model=SerpVolatilityAnalyzeResponse,
    status_code=status.HTTP_200_OK,
    summary="Compute SERP volatility index and detect rank anomalies",
    description="Analyzes keyword rank snapshots, calculates volatility score (0-10), classifies movement types, detects statistical outliers via Z-scores, attributes drops to algorithm rollouts vs technical penalties, and recommends remediation actions.",
)
async def analyze_serp_volatility(request: SerpVolatilityAnalyzeRequest) -> SerpVolatilityAnalyzeResponse:
    """Analyze ranking movements across a keyword portfolio."""
    if not request.domain or not request.domain.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Domain must not be empty.",
        )
    if not request.snapshots:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one keyword rank snapshot must be provided.",
        )

    try:
        response = SerpVolatilityEngine.analyze(request)
        return response
    except ValueError as ve:
        logger.warning(f"Validation error in SERP volatility analysis: {ve}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as exc:
        logger.error(f"Unexpected error in SERP volatility analysis: {exc}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to analyze SERP volatility.",
        )


@router.get(
    "/thresholds",
    response_model=SerpVolatilityThresholdsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get SERP volatility reference scale and anomaly criteria",
    description="Returns severity bands (Calm, Moderate, High, Stormy), rank movement classification rules, and root-cause attribution criteria.",
)
async def get_volatility_thresholds() -> SerpVolatilityThresholdsResponse:
    """Retrieve reference thresholds and criteria for SERP volatility analysis."""
    try:
        return SerpVolatilityEngine.get_thresholds()
    except Exception as exc:
        logger.error(f"Unexpected error fetching volatility thresholds: {exc}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch volatility thresholds.",
        )
