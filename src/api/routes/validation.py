"""FastAPI routes for SEO/GEO Phase 10 Validation Engine (TASK-114).

Satisfies docs/PROJECT_SPEC.md Section 5 Phase 10 (VALIDATION).
Provides multi-dimensional SEO quality scoring, 12-gate compliance checking,
and actionable publishing readiness evaluation.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    ContentValidationRequest,
    ContentValidationResponse,
    GateAuditResult,
    ValidationStandardsResponse,
)
from src.api.validation_engine import ValidationEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.Validation")

validation_router = APIRouter(
    prefix="/api/v1/validation",
    tags=["Validation & SEO Quality Engine"],
)

_engine = ValidationEngine()


@validation_router.post(
    "/audit",
    response_model=ContentValidationResponse,
    summary="Run full 12-gate SEO quality and readiness validation",
)
def audit_content_quality(request: ContentValidationRequest) -> ContentValidationResponse:
    """Evaluate article content, metadata, schema, and media against all 12 validation gates."""
    try:
        return _engine.audit_content(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Validation audit error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Validation audit error.",
        ) from exc


@validation_router.post(
    "/gate/{gate_id}",
    response_model=GateAuditResult,
    summary="Evaluate single SEO validation gate",
)
def audit_single_validation_gate(gate_id: str, request: ContentValidationRequest) -> GateAuditResult:
    """Evaluate a specific validation gate by machine identifier."""
    try:
        return _engine.audit_single_gate(gate_id, request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Gate evaluation error for gate %s: %s", gate_id, exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gate evaluation error.",
        ) from exc


@validation_router.get(
    "/standards",
    response_model=ValidationStandardsResponse,
    summary="Retrieve validation standards and scoring rules catalog",
)
def get_validation_standards() -> ValidationStandardsResponse:
    """Retrieve complete catalog of 12 validation gates, dimensional weights, and readiness thresholds."""
    try:
        return _engine.get_standards()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Standards retrieval error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Standards retrieval error.",
        ) from exc
