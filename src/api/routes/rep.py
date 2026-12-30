"""FastAPI routes for Robots Exclusion Protocol (REP), X-Robots-Tag & Directive Conflicts (TASK-095)."""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.rep_engine import RepEngine
from src.api.schemas import (
    RepAuditRequest,
    RepAuditResult,
    RepBatchAuditRequest,
    RepBatchAuditResponse,
    RepRuleGenerateRequest,
    RepRuleGenerateResponse,
    RepStandardsCatalogResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/rep",
    tags=["Robots Exclusion Protocol (REP) & Directives"],
)


@router.post(
    "/audit",
    response_model=RepAuditResult,
    status_code=status.HTTP_200_OK,
    summary="Audit indexing directives across headers, HTML meta, robots.txt, and sitemaps",
)
def audit_rep_directives(request: RepAuditRequest) -> RepAuditResult:
    """Audit single URL for conflicting robots directives, Disallow+noindex traps, and Discover readiness."""
    if not request.url or not request.url.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL must not be empty.",
        )

    try:
        return RepEngine.audit_url(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error during REP audit: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Unexpected error during REP audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit REP directives.",
        )


@router.post(
    "/audit-batch",
    response_model=RepBatchAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit multiple URLs in bulk, identifying systemic indexing conflicts and crawl traps",
)
def audit_rep_batch(request: RepBatchAuditRequest) -> RepBatchAuditResponse:
    """Run batch diagnostic across URLs to compute aggregate REP health, Discover readiness, and conflict counts."""
    try:
        return RepEngine.audit_batch(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error during batch REP audit: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Unexpected error during batch REP audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit REP batch.",
        )


@router.post(
    "/generate",
    response_model=RepRuleGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate standardized robots directive code (HTML, Nginx, Apache, Next.js)",
)
def generate_rep_code(request: RepRuleGenerateRequest) -> RepRuleGenerateResponse:
    """Generate optimized, syntax-validated robots directives for HTML, web server headers, or Next.js metadata."""
    try:
        return RepEngine.generate_rule(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error generating REP code: %s", e)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Unexpected error generating REP code: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate REP code.",
        )


@router.get(
    "/standards",
    response_model=RepStandardsCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get reference guide on Robots Exclusion Protocol directives, precedence, and traps",
)
def get_rep_standards_catalog() -> RepStandardsCatalogResponse:
    """Retrieve official reference catalog for standard & extended directives, precedence rules, and anti-patterns."""
    try:
        return RepEngine.get_standards_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error retrieving REP standards catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch REP standards catalog.",
        )
