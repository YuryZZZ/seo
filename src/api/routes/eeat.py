"""
E-E-A-T & Brand Authority Evaluation API Routes (TASK-086).
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.eeat_engine import EEATEngine
from src.api.schemas import (
    AuthorAuditRequest,
    AuthorAuditResponse,
    EEATBenchmarkResponse,
    EEATContentInput,
    EEATEvaluationResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.EEAT")

eeat_router = APIRouter(prefix="/api/v1/eeat", tags=["eeat"])


@eeat_router.post(
    "/evaluate",
    response_model=EEATEvaluationResponse,
    summary="Evaluate Content E-E-A-T & Brand Authority",
    description="Scores content across Experience, Expertise, Authoritativeness, and Trustworthiness with dynamic YMYL scaling.",
)
async def evaluate_eeat(request: EEATContentInput) -> EEATEvaluationResponse:
    try:
        return EEATEngine.evaluate_content(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to evaluate E-E-A-T content: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to evaluate E-E-A-T content.",
        ) from exc


@eeat_router.post(
    "/author-audit",
    response_model=AuthorAuditResponse,
    summary="Audit Author Entity Authority & Schema Readiness",
    description="Audits author credentials, scholarly publication records, and sameAs authority profile links.",
)
async def audit_author(request: AuthorAuditRequest) -> AuthorAuditResponse:
    try:
        return EEATEngine.audit_author(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to audit author entity: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit author entity.",
        ) from exc


@eeat_router.get(
    "/benchmarks",
    response_model=EEATBenchmarkResponse,
    summary="Get E-E-A-T Industry Benchmarks & Scoring Rubric",
    description="Retrieves target industry benchmark scores, dynamic YMYL weight models, and evaluation rubrics.",
)
async def get_eeat_benchmarks() -> EEATBenchmarkResponse:
    try:
        return EEATEngine.get_benchmarks()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve E-E-A-T benchmarks: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve E-E-A-T benchmarks.",
        ) from exc
