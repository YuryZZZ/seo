"""
FastAPI route definitions for Keyword Cannibalization & Content Overlap Engine.
"""

from __future__ import annotations

import logging
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, status

from ..cannibalization_engine import INTENT_INDICATORS, KeywordCannibalizationEngine
from ..schemas import (
    CandidateCheckRequest,
    CandidateCheckResponse,
    CorpusAuditRequest,
    CorpusAuditResponse,
    IntentClassificationRequest,
    IntentClassificationResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.Cannibalization")

router = APIRouter(prefix="/api/v1/cannibalization", tags=["cannibalization"])


@router.post(
    "/check",
    response_model=CandidateCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Check candidate page for keyword cannibalization against existing corpus",
)
async def check_candidate(request: CandidateCheckRequest) -> CandidateCheckResponse:
    """
    Evaluate a candidate article against an existing site corpus.
    Calculates keyword overlap, title tag similarity, heading structure overlap,
    and search intent clash to return risk scores and remediation directives.
    """
    try:
        return KeywordCannibalizationEngine.check_candidate(
            candidate=request.candidate,
            existing_corpus=request.existing_corpus,
            threshold=request.threshold,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to check keyword cannibalization: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to check keyword cannibalization.",
        )


@router.post(
    "/audit-corpus",
    response_model=CorpusAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit entire corpus or batch for internal cannibalization clusters",
)
async def audit_corpus(request: CorpusAuditRequest) -> CorpusAuditResponse:
    """
    Execute pairwise cross-comparison across all pages in a corpus or batch.
    Identifies conflicting pairs and computes connected cannibalization clusters.
    """
    try:
        return KeywordCannibalizationEngine.audit_corpus(
            pages=request.pages,
            threshold=request.threshold,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to audit corpus for cannibalization: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit corpus for cannibalization.",
        )


@router.post(
    "/classify-intent",
    response_model=IntentClassificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Classify primary search intent for a query or title",
)
async def classify_intent(request: IntentClassificationRequest) -> IntentClassificationResponse:
    """
    Classify the primary search intent (informational, commercial, transactional, navigational)
    from a keyword, query, or title using lexical indicators.
    """
    try:
        intent, confidence, indicators = KeywordCannibalizationEngine.classify_search_intent(request.query)
        return IntentClassificationResponse(
            query=request.query,
            detected_intent=intent,
            confidence=confidence,
            matched_indicators=indicators,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to classify search intent: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to classify search intent.",
        )


@router.get(
    "/rules",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Retrieve scoring weights, risk thresholds, and remediation directives",
)
async def get_cannibalization_rules() -> Dict[str, Any]:
    """
    Return transparency metadata regarding weights, thresholds, and actions.
    """
    return {
        "scoring_weights": {
            "keyword_overlap": 0.45,
            "title_overlap": 0.25,
            "heading_overlap": 0.20,
            "search_intent_match": 0.10,
        },
        "intent_divergence_multiplier": 0.70,
        "risk_levels": {
            "CRITICAL": {"min_score": 80.0, "max_score": 100.0},
            "HIGH": {"min_score": 65.0, "max_score": 79.9},
            "MEDIUM": {"min_score": 40.0, "max_score": 64.9},
            "LOW": {"min_score": 0.0, "max_score": 39.9},
        },
        "actions": {
            "merge_content": "Severe cannibalization risk with identical intent. Consolidate or 301 redirect.",
            "differentiate_intent": "Topical keyword overlap but distinct intent. Differentiate headings and call-to-actions.",
            "retarget_keyword": "Keyword collision with different content structures. Retarget to distinct long-tail modifier.",
            "proceed": "Low overlap (<40). Safe to publish.",
        },
        "supported_intents": [
            "informational",
            "commercial",
            "transactional",
            "navigational",
        ],
        "indicator_samples": {
            intent.value: samples[:5] for intent, samples in INTENT_INDICATORS.items()
        },
    }
