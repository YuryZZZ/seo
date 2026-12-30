"""FastAPI Router for Information Gain, Citational Authority & AI Overview Fact-Density (TASK-102).

Exposes endpoints for auditing document Information Gain, Fact Density, and Quotability,
comparing candidate documents against competitor corpus baselines, and retrieving the
standards catalog for patent guidelines and heuristics.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.information_gain_engine import InformationGainEngine
from src.api.schemas import (
    FreshnessDecayRequest,
    FreshnessDecayResponse,
    InformationGainAuditRequest,
    InformationGainAuditResponse,
    InformationGainCatalogResponse,
    InformationGainCompareRequest,
    InformationGainCompareResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.InformationGain")

router = APIRouter(
    prefix="/api/v1/information-gain",
    tags=["Information Gain & Fact Density Engine"],
)

engine = InformationGainEngine()


@router.post(
    "/audit",
    response_model=InformationGainAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Document for Information Gain, Fact-Density & Fluff",
    description=(
        "Performs comprehensive document audit evaluating empirical fact density, "
        "detecting AI boilerplate and synthetic clichés, calculating Google Information Gain score, "
        "evaluating QDF freshness decay, and assessing LLM quotability for Google AI Overviews and Perplexity citations."
    ),
)
async def audit_information_gain_endpoint(
    request: InformationGainAuditRequest,
) -> InformationGainAuditResponse:
    """Audit single document for fact density, fluff, freshness, and Information Gain."""
    try:
        if not request.content or not request.content.strip():
            raise ValueError("Audited document content cannot be empty.")

        return engine.audit_document(
            content=request.content,
            title=request.title,
            target_query=request.target_query,
            publication_date=request.publication_date,
            topic_category=request.topic_category,
            reference_year=request.reference_year,
            competitor_corpus=request.competitor_corpus,
        )
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in Information Gain audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing Information Gain audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute Information Gain audit.",
        )


@router.post(
    "/freshness-decay",
    response_model=FreshnessDecayResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate Content Freshness, QDF Decay & Outdated Signals",
    description=(
        "Evaluates document temporal decay using Query Deserves Freshness (QDF) half-life modeling, "
        "detects obsolete year markers, stale temporal phrases, and historical projections, and generates "
        "an actionable refresh roadmap."
    ),
)
async def evaluate_freshness_decay_endpoint(
    request: FreshnessDecayRequest,
) -> FreshnessDecayResponse:
    """Evaluate content for temporal decay risk, QDF half-life, and obsolescence."""
    try:
        if not request.content or not request.content.strip():
            raise ValueError("Content to evaluate cannot be empty.")

        return engine.evaluate_freshness_decay_response(
            content=request.content,
            topic_category=request.topic_category,
            publication_date=request.publication_date,
            reference_year=request.reference_year,
        )
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in Freshness Decay evaluation: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing Freshness Decay evaluation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to evaluate content decay.",
        )


@router.post(
    "/compare",
    response_model=InformationGainCompareResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare Document Against Competitor Corpus",
    description=(
        "Benchmarks candidate content against a competitor corpus using Google Patent US 10,956,521 "
        "and US 11,599,576 principles to measure novel vocabulary, unique bigrams, shared consensus "
        "topics, and factual density advantage."
    ),
)
async def compare_information_gain_endpoint(
    request: InformationGainCompareRequest,
) -> InformationGainCompareResponse:
    """Benchmark target document against competitor articles."""
    try:
        if not request.target_content or not request.target_content.strip():
            raise ValueError("Target content cannot be empty.")
        if not request.competitor_contents or len(request.competitor_contents) == 0:
            raise ValueError("At least one competitor document must be provided for comparison.")
        for idx, doc in enumerate(request.competitor_contents):
            if not doc or not doc.strip():
                raise ValueError(f"Competitor document at index {idx} cannot be empty.")

        return engine.compare_competitors(
            target_content=request.target_content,
            competitor_contents=request.competitor_contents,
            target_query=request.target_query,
        )
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in competitor comparison: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing competitor comparison: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute competitor comparison.",
        )


@router.get(
    "/catalog",
    response_model=InformationGainCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Information Gain Standards & Heuristics Catalog",
    description=(
        "Returns the authoritative reference directory of Google Information Gain patent principles, "
        "synthetic cliché categories, empirical fact extraction heuristics, and GEO scoring dimensions."
    ),
)
async def get_information_gain_catalog_endpoint() -> InformationGainCatalogResponse:
    """Retrieve catalog of guidelines, clichés, and patent heuristics."""
    try:
        return engine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving Information Gain catalog: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve catalog.",
        )
