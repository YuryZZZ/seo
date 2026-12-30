"""FastAPI Route Handlers for People Also Ask (PAA) & Search Intent Intelligence (TASK-111)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, status

from src.api.paa_engine import PaaEngine
from src.api.schemas import (
    FaqSchemaGenerateRequest,
    FaqSchemaGenerateResponse,
    PaaClusterRequest,
    PaaClusterResponse,
    PaaStandardsResponse,
    SearchIntentClassifyRequest,
    SearchIntentClassifyResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/paa", tags=["People Also Ask & Search Intent"])
engine = PaaEngine()


@router.post(
    "/classify-intent",
    response_model=SearchIntentClassifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Classify Query Search Intent",
    description="Classify search queries across Informational, Commercial, Transactional, Navigational, and Local dimensions with SERP feature correlation.",
)
def classify_intent(request: SearchIntentClassifyRequest) -> Any:
    """Classify search query intent and return recommended content strategy."""
    try:
        return engine.classify_intent(request)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error during search intent classification: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Search intent classification failed.",
        )


@router.post(
    "/cluster",
    response_model=PaaClusterResponse,
    status_code=status.HTTP_200_OK,
    summary="Cluster People Also Ask Questions",
    description="Group raw or extracted PAA questions into thematic clusters with intent, answer format, and optimized H2 suggestions.",
)
def cluster_questions(request: PaaClusterRequest) -> Any:
    """Cluster PAA questions and generate answer formatting blueprints."""
    try:
        return engine.cluster_questions(request)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error during PAA question clustering: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="PAA question clustering failed.",
        )


@router.post(
    "/generate-faq-schema",
    response_model=FaqSchemaGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Schema.org FAQPage Structured Data",
    description="Synthesize Schema.org FAQPage or QAPage JSON-LD markup with Google guideline and HTML tag validation.",
)
def generate_faq_schema(request: FaqSchemaGenerateRequest) -> Any:
    """Generate Schema.org FAQPage JSON-LD markup."""
    try:
        return engine.generate_faq_schema(request)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error during FAQ schema generation: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="FAQ schema generation failed.",
        )


@router.get(
    "/standards",
    response_model=PaaStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get PAA & Search Intent Standards",
    description="Retrieve authoritative standards reference on Google SERP features, PAA dynamics, and Featured Snippets.",
)
def get_standards() -> Any:
    """Retrieve authoritative Google search intent and PAA standards."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error retrieving PAA standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve PAA standards.",
        )
