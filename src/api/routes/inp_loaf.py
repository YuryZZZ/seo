"""FastAPI Router for Core Web Vitals RUM, INP & LoAF Diagnostic Engine (TASK-103).

Exposes endpoints for auditing field RUM interaction corpora for Interaction to Next Paint (INP),
diagnosing single interaction subparts, attributing delays via Long Animation Frames (LoAF),
and retrieving authoritative Web Vitals benchmarks.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.inp_loaf_engine import InpLoafEngine
from src.api.schemas import (
    LoafStandardsCatalogResponse,
    RumAuditRequest,
    RumAuditResponse,
    SingleInteractionAuditRequest,
    SingleInteractionAuditResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.InpLoaf")

router = APIRouter(
    prefix="/api/v1/inp-loaf",
    tags=["Core Web Vitals RUM & LoAF"],
)

engine = InpLoafEngine()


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
