"""FastAPI routes for HTTP Redirect Chains, Loops & Canonical Authority Consolidation (TASK-094)."""

import logging
import math
from fastapi import APIRouter, HTTPException, status

from src.api.redirect_engine import RedirectEngine
from src.api.schemas import (
    RedirectBatchAuditRequest,
    RedirectBatchAuditResponse,
    RedirectRuleGenerateRequest,
    RedirectRuleGenerateResponse,
    RedirectStandardsCatalogResponse,
    RedirectTraceRequest,
    RedirectTraceResult,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/redirects",
    tags=["Redirects & Canonical Engine"],
)


def _ensure_finite_hop_latencies(trace: RedirectTraceRequest) -> None:
    for hop in trace.hops or []:
        if hop.latency_ms is not None and not math.isfinite(hop.latency_ms):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Hop latency_ms must be a finite number.",
            )


@router.post(
    "/trace",
    response_model=RedirectTraceResult,
    status_code=status.HTTP_200_OK,
    summary="Trace and diagnose an HTTP redirect chain, detecting loops and link equity loss",
)
def trace_redirect_path(request: RedirectTraceRequest) -> RedirectTraceResult:
    """Trace a sequence of redirect hops, checking for loops, temporary leaks, and canonical conflicts."""
    if not request.initial_url or not request.initial_url.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Initial URL must not be empty.",
        )
    _ensure_finite_hop_latencies(request)

    try:
        return RedirectEngine.trace_path(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error tracing redirect path: {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error tracing redirect path: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to trace redirect path.",
        )


@router.post(
    "/audit-batch",
    response_model=RedirectBatchAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit multiple redirect paths in bulk, computing overall health and equity preservation",
)
def audit_redirect_batch(request: RedirectBatchAuditRequest) -> RedirectBatchAuditResponse:
    """Audit a collection of redirect traces to identify systemic chains, loops, and crawl waste."""
    for trace in request.traces or []:
        _ensure_finite_hop_latencies(trace)
    try:
        return RedirectEngine.audit_batch(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error during batch redirect audit: {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error during batch redirect audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit redirect batch.",
        )


@router.post(
    "/generate-rules",
    response_model=RedirectRuleGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate direct 1-hop server configuration rules (Nginx, Apache, Cloudflare, Next.js)",
)
def generate_redirect_rules(request: RedirectRuleGenerateRequest) -> RedirectRuleGenerateResponse:
    """Compile multi-hop chains into direct single-hop web server rewrite directives."""
    if not request.redirect_pairs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one redirect pair must be provided to generate server rules.",
        )

    try:
        return RedirectEngine.generate_server_rules(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error generating server rules: {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error generating server rules: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate server rules.",
        )


@router.get(
    "/standards",
    response_model=RedirectStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get reference guide on HTTP redirect standards, PageRank preservation, and crawler limits",
)
def get_redirect_standards_catalog() -> RedirectStandardsCatalogResponse:
    """Retrieve reference catalog of HTTP redirect status codes, Google crawl depth limits, and server templates."""
    try:
        return RedirectEngine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving redirect standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch redirect standards catalog.",
        )
