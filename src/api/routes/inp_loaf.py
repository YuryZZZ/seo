"""FastAPI Router for Core Web Vitals RUM, INP & LoAF Diagnostic Engine (TASK-103).

Exposes endpoints for auditing field RUM interaction corpora for Interaction to Next Paint (INP),
diagnosing single interaction subparts, attributing delays via Long Animation Frames (LoAF),
and retrieving authoritative Web Vitals benchmarks.
"""

from __future__ import annotations

import logging
import math
from typing import Iterable, Optional
from fastapi import APIRouter, HTTPException, status

from src.api.inp_loaf_engine import InpLoafEngine
from src.api.schemas import (
    LoafStandardsCatalogResponse,
    RumAuditRequest,
    RumAuditResponse,
    RumInteractionSample,
    SingleInteractionAuditRequest,
    SingleInteractionAuditResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.InpLoaf")

router = APIRouter(
    prefix="/api/v1/inp-loaf",
    tags=["Core Web Vitals RUM & LoAF"],
)

engine = InpLoafEngine()


def _ensure_finite_floats(values: Iterable[Optional[float]], field_context: str) -> None:
    """Reject NaN/Infinity float inputs with HTTP 422 before INP/LoAF scoring."""
    for val in values:
        if val is not None and not math.isfinite(val):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{field_context} must contain finite numeric values.",
            )


def _ensure_finite_interaction(sample: RumInteractionSample) -> None:
    st = sample.subpart_timings
    values: list[Optional[float]] = [
        sample.timestamp_ms,
        st.input_delay_ms,
        st.processing_duration_ms,
        st.presentation_delay_ms,
        st.total_duration_ms,
    ]
    for loaf in sample.associated_loaf_entries:
        values.extend(
            [
                loaf.frame_duration_ms,
                loaf.blocking_duration_ms,
                loaf.style_and_layout_duration_ms,
                loaf.render_start_delay_ms,
            ]
        )
        for script in loaf.scripts:
            values.append(script.execution_duration_ms)
    _ensure_finite_floats(values, "Interaction timing metrics")


@router.post(
    "/audit",
    response_model=RumAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit RUM Interaction Corpus for INP and LoAF",
    description=(
        "Performs field aggregation of user sessions, computes p75/p90 Interaction to Next Paint (INP), "
        "decomposes subparts into Input Delay, Processing Duration, and Presentation Delay, "
        "and attributes latency bottlenecks to specific scripts via W3C Long Animation Frames (LoAF)."
    ),
)
async def audit_rum_corpus_endpoint(
    request: RumAuditRequest,
) -> RumAuditResponse:
    """Run comprehensive RUM session corpus audit with INP and LoAF diagnostics."""
    try:
        if not request.url or not request.url.strip():
            raise ValueError("Target URL cannot be empty.")

        if not request.session_samples and not request.interaction_samples:
            raise ValueError("No interaction samples or sessions provided for audit.")

        for session in request.session_samples:
            for sample in session:
                _ensure_finite_interaction(sample)
        for sample in request.interaction_samples or []:
            _ensure_finite_interaction(sample)

        return engine.audit_rum_corpus(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in RUM INP audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing RUM INP audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute RUM INP audit.",
        )


@router.post(
    "/interaction",
    response_model=SingleInteractionAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Diagnose Single Interaction Subparts and LoAF Attribution",
    description=(
        "Analyzes an individual user gesture, breaks down latency into discrete subparts, "
        "correlates with Long Animation Frame entries, and provides immediate code remediations."
    ),
)
async def diagnose_interaction_endpoint(
    request: SingleInteractionAuditRequest,
) -> SingleInteractionAuditResponse:
    """Run detailed diagnostic on a single interaction sample."""
    try:
        if not request.interaction.interaction_id or not request.interaction.interaction_id.strip():
            raise ValueError("Interaction ID cannot be empty.")

        _ensure_finite_interaction(request.interaction)

        return engine.diagnose_single_interaction(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in interaction diagnostic: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing interaction diagnostic: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to diagnose interaction.",
        )


@router.get(
    "/standards",
    response_model=LoafStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get CrUX INP Thresholds and LoAF Specification Standards",
    description=(
        "Returns official Google CrUX INP passing criteria (p75 <= 200ms), subpart latency budgets, "
        "W3C Long Animation Frames parameters, and production code remediation templates."
    ),
)
async def get_loaf_standards_endpoint() -> LoafStandardsCatalogResponse:
    """Retrieve authoritative Core Web Vitals INP and LoAF specification guidelines."""
    try:
        return engine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving LoAF standards: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve standards catalog.",
        )
