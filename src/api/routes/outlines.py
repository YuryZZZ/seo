"""
REST Endpoints for Topic Hierarchy & Semantic Content Outline Architect Engine (TASK-084).
"""

import logging
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, status

from src.api.outline_engine import OutlineEngine
from src.api.schemas import (
    OutlineGenerateRequest,
    OutlineGenerateResponse,
    OutlineScoreRequest,
    OutlineScoreResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.Outlines")

outlines_router = APIRouter(prefix="/api/v1/outlines", tags=["Outlines"])
router = outlines_router


@router.post(
    "/generate",
    response_model=OutlineGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Semantic Content Outline",
    description=(
        "Generate a structured heading hierarchy (H1->H2->H3) optimized for search intent, "
        "GEO AI overviews, snippet baits, and granular word count budget allocations."
    ),
)
async def generate_outline(request: OutlineGenerateRequest) -> OutlineGenerateResponse:
    try:
        return OutlineEngine.generate_outline(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate content outline: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate content outline.",
        )


@router.post(
    "/score",
    response_model=OutlineScoreResponse,
    status_code=status.HTTP_200_OK,
    summary="Score Heading Outline Structure",
    description=(
        "Evaluate heading depth, question percentage, keyword coverage, and snippet bait "
        "readiness against SEO and GEO quality standards."
    ),
)
async def score_outline(request: OutlineScoreRequest) -> OutlineScoreResponse:
    try:
        return OutlineEngine.score_outline(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to score outline: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to score outline.",
        )


@router.get(
    "/templates",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="List Outline Structural Templates",
    description="Retrieve available outline templates, search intent mappings, and snippet bait types.",
)
async def list_templates() -> Dict[str, Any]:
    try:
        return OutlineEngine.get_templates()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to list outline templates: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list outline templates.",
        )
