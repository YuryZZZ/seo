"""FastAPI Router for W3C Server-Timing, HTTP 103 Early Hints & Resource Hints (TASK-106).

Exposes endpoints for auditing Server-Timing headers, evaluating HTML and Link header
resource hints, diagnosing critical request chains, generating RFC 8297 Early Hints
configurations, and retrieving authoritative performance standards.
"""

from __future__ import annotations

import logging
import math
from typing import Iterable, Optional
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    EarlyHintsGenerationRequest,
    EarlyHintsGenerationResponse,
    ResourceHintAuditRequest,
    ResourceHintAuditResponse,
    ServerTimingAuditRequest,
    ServerTimingAuditResponse,
    ServerTimingStandardsResponse,
)
from src.api.server_timing_engine import ServerTimingEngine

logger = logging.getLogger("SEO_GEO_Framework.Routes.ServerTiming")

router = APIRouter(
    prefix="/api/v1/server-timing",
    tags=["Server-Timing & Resource Hints"],
)

engine = ServerTimingEngine()


def _ensure_finite_floats(values: Iterable[Optional[float]], field_context: str) -> None:
    """Reject NaN/Infinity float inputs with HTTP 422 before timing/hint analysis."""
    for val in values:
        if val is not None and not math.isfinite(val):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{field_context} must contain finite numeric values.",
            )


@router.post(
    "/audit-timing",
    response_model=ServerTimingAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit W3C Server-Timing Header and TTFB Attribution",
    description=(
        "Parses W3C Server-Timing header metrics, categorizes execution stages (database, "
        "caching, rendering, auth, upstream network), calculates server-to-TTFB ratios, "
        "and identifies dominant backend latency bottlenecks."
    ),
)
async def audit_server_timing_endpoint(
    request: ServerTimingAuditRequest,
) -> ServerTimingAuditResponse:
    """Audit Server-Timing header metrics and analyze backend latency distribution."""
    try:
        if not request.server_timing_header or not request.server_timing_header.strip():
            raise ValueError("Server-Timing header cannot be empty.")

        _ensure_finite_floats(
            [request.ttfb_ms, request.threshold_slow_server_ms],
            "Server-Timing numeric parameters",
        )

        return engine.audit_server_timing(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in Server-Timing audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in Server-Timing audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error processing Server-Timing audit.",
        )


@router.post(
    "/audit-hints",
    response_model=ResourceHintAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Resource Hints and Critical Request Chains",
    description=(
        "Analyzes HTML <link> tags and HTTP Link headers for preload, preconnect, prefetch, "
        "and dns-prefetch anti-patterns (e.g., missing crossorigin on font preloads, missing as attribute, "
        "excessive preconnect origins >3, redundant dns-prefetch). Evaluates critical request chain depth and latency."
    ),
)
async def audit_resource_hints_endpoint(
    request: ResourceHintAuditRequest,
) -> ResourceHintAuditResponse:
    """Audit resource hints, critical request paths, and anti-pattern risks."""
    try:
        has_content = (
            (request.html_content and request.html_content.strip())
            or (request.link_headers and len(request.link_headers) > 0)
            or (request.hints and len(request.hints) > 0)
            or (request.critical_chain and len(request.critical_chain) > 0)
        )
        if not has_content:
            raise ValueError(
                "At least one of 'html_content', 'link_headers', 'hints', or 'critical_chain' must be provided."
            )

        numeric_values: list[Optional[float]] = []
        for hint in request.hints or []:
            numeric_values.append(hint.transfer_size_kb)
        for node in request.critical_chain or []:
            numeric_values.extend([node.duration_ms, node.transfer_size_kb])
        _ensure_finite_floats(numeric_values, "Resource hint numeric parameters")

        return engine.audit_resource_hints(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in resource hints audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in resource hints audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error processing resource hints audit.",
        )


@router.post(
    "/generate-early-hints",
    response_model=EarlyHintsGenerationResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate RFC 8297 Early Hints & Multi-Platform Server Configs",
    description=(
        "Synthesizes RFC 8297 Link headers for HTTP 103 Early Hints, corresponding HTML <link> elements, "
        "and ready-to-deploy configuration snippets for Cloudflare Workers, Nginx, Apache, and Next.js."
    ),
)
async def generate_early_hints_endpoint(
    request: EarlyHintsGenerationRequest,
) -> EarlyHintsGenerationResponse:
    """Synthesize RFC 8297 Early Hints headers and multi-platform server configuration snippets."""
    try:
        has_items = any([
            request.preload_styles,
            request.preload_fonts,
            request.preload_scripts,
            request.preconnect_origins,
            request.prefetch_urls,
        ])
        if not has_items:
            raise ValueError("At least one resource or origin must be provided to generate Early Hints.")

        return engine.generate_early_hints(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in Early Hints generation: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Unexpected error in Early Hints generation: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error generating Early Hints.",
        )


@router.get(
    "/catalog",
    response_model=ServerTimingStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Server-Timing, Early Hints & Resource Hint Standards Catalog",
    description=(
        "Provides authoritative specifications, RFC 8297 documentation, Chromium performance rules, "
        "and Core Web Vitals TTFB benchmarks."
    ),
)
async def get_server_timing_standards_endpoint() -> ServerTimingStandardsResponse:
    """Retrieve reference standards for Server-Timing and HTTP 103 Early Hints."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error fetching standards catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve standards catalog.",
        )
