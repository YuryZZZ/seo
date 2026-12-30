"""FastAPI Router for Core Web Vitals RUM, INP & LoAF Diagnostic Engine (TASK-103).

Exposes endpoints for auditing user interaction subpart latency (Input Delay,
Processing Duration, Presentation Delay), evaluating Long Animation Frame (LoAF) API entries,
aggregating field RUM web vitals distributions, and assessing Google Page Experience compliance.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Response, status

from src.api.cwv_rum_engine import CwvRumEngine
from src.api.schemas import (
    LoafAuditRequest,
    LoafAuditResponse,
    LoafStandardsCatalogResponse,
    RumAggregationRequest,
    RumAggregationResponse,
    RumAuditRequest,
    RumAuditResponse,
    SingleInteractionAuditRequest,
    SingleInteractionAuditResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.CwvRum")

router = APIRouter(
    prefix="/api/v1/cwv-rum",
    tags=["Core Web Vitals RUM & LoAF Diagnostics"],
)


def _ensure_finite_floats(value: Any, label: str) -> None:
    """Reject NaN/Infinity floats anywhere in CWV RUM payloads with HTTP 422."""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{label} numeric fields must be finite numbers.",
            )
    elif isinstance(value, dict):
        for v in value.values():
            _ensure_finite_floats(v, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _ensure_finite_floats(item, label)


@router.post(
    "/audit-interaction",
    response_model=SingleInteractionAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Single User Interaction Latency & LoAF Attribution",
    description=(
        "Decomposes a single interaction sample into Input Delay, Processing Duration, and Presentation Delay. "
        "Calculates dominant subpart bottleneck and correlates overlapping Long Animation Frame (LoAF) scripts."
    ),
)
async def audit_single_interaction_endpoint(
    request: SingleInteractionAuditRequest,
) -> SingleInteractionAuditResponse:
    """Audit single user interaction sample with subpart decomposition and LoAF attribution."""
    _ensure_finite_floats(request.model_dump(), "Interaction audit")
    try:
        return CwvRumEngine.audit_single_interaction(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to audit single interaction: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Interaction audit failed.",
        ) from exc


@router.post(
    "/audit",
    response_model=RumAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit RUM Interaction Corpus for Page INP",
    description=(
        "Evaluates a corpus of user sessions and interactions against Google CrUX p75 INP standards. "
        "Applies CrUX 98th-percentile outlier protection, identifies offending DOM selectors, and ranks culprit scripts."
    ),
)
async def audit_rum_corpus_endpoint(
    request: RumAuditRequest,
) -> RumAuditResponse:
    """Audit multi-session RUM interaction dataset for CrUX-aligned INP health."""
    _ensure_finite_floats(request.model_dump(), "RUM corpus audit")
    try:
        return CwvRumEngine.audit_rum_corpus(request)
    except HTTPException:
        raise
    except ValueError as exc:
        logger.warning("Validation error in RUM corpus audit: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("Failed to audit RUM corpus: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="RUM corpus audit failed.",
        ) from exc


@router.post(
    "/audit-loaf",
    response_model=LoafAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Long Animation Frame (LoAF) API Entries",
    description=(
        "Analyzes Chromium 123+ Long Animation Frame entries, calculates total blocking duration, "
        "identifies culprit scripts by URL and invoker type, and detects forced synchronous reflows."
    ),
)
async def audit_loaf_endpoint(
    request: LoafAuditRequest,
) -> LoafAuditResponse:
    """Diagnose a collection of Long Animation Frame entries."""
    _ensure_finite_floats(request.model_dump(), "LoAF audit")
    try:
        return CwvRumEngine.diagnose_loaf_frames(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to audit LoAF entries: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LoAF audit failed.",
        ) from exc


@router.post(
    "/aggregate",
    response_model=RumAggregationResponse,
    status_code=status.HTTP_200_OK,
    summary="Aggregate Field RUM CWV Beacons & Evaluate Page Experience",
    description=(
        "Aggregates raw real-user monitoring beacons for LCP, INP, CLS, FCP, and TTFB. "
        "Computes p50, p75, p90, and p95 distributions and evaluates Google Page Experience pass/fail status."
    ),
)
async def aggregate_rum_beacons_endpoint(
    request: RumAggregationRequest,
) -> RumAggregationResponse:
    """Aggregate raw CWV metric beacons and assess Google Page Experience status."""
    _ensure_finite_floats(request.model_dump(), "RUM beacon aggregation")
    try:
        return CwvRumEngine.aggregate_cwv_beacons(request)
    except HTTPException:
        raise
    except ValueError as exc:
        logger.warning("Validation error in RUM beacon aggregation: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("Failed to aggregate RUM beacons: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="RUM aggregation failed.",
        ) from exc


@router.get(
    "/standards",
    response_model=LoafStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Google CrUX INP Standards & LoAF Specification",
    description=(
        "Returns authoritative Google CrUX INP rating thresholds, subpart budgets, "
        "W3C Long Animation Frame API parameters, and production-ready remediation code patterns."
    ),
)
async def get_standards_catalog_endpoint() -> LoafStandardsCatalogResponse:
    """Retrieve authoritative CWV INP standards and LoAF specifications."""
    try:
        return CwvRumEngine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve standards catalog: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve standards.",
        ) from exc


@router.get(
    "/snippet",
    status_code=status.HTTP_200_OK,
    summary="Get Client-Side RUM & LoAF Beacon Collection Snippet",
    description="Returns lightweight production JavaScript snippet for PerformanceObserver RUM & LoAF tracking.",
)
async def get_client_snippet_endpoint() -> Response:
    """Retrieve client-side PerformanceObserver beacon snippet."""
    try:
        snippet_js = CwvRumEngine.get_client_snippet()
        return Response(content=snippet_js, media_type="application/javascript")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate client snippet: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate snippet.",
        ) from exc
