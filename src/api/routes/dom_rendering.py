"""
FastAPI router for JavaScript Rendering Budget, Dynamic Hydration & DOM Depth Optimization (TASK-100).

Provides endpoints for:
- DOM tree complexity, maximum depth, node count, and fanout analysis
- JavaScript hydration and main-thread execution budget modeling
- Authoritative standards, WRS timeout benchmarks, and best practices catalog
"""

import logging
import math
from fastapi import APIRouter, HTTPException, status

from src.api.dom_rendering_engine import DomRenderingEngine
from src.api.schemas import (
    DomComplexityRequest,
    DomComplexityResponse,
    DomOptimizationCatalogResponse,
    HydrationBudgetRequest,
    HydrationBudgetResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.DomRendering")

dom_rendering_router = APIRouter(
    prefix="/api/v1/dom-rendering",
    tags=["dom-rendering"],
)
router = dom_rendering_router


@dom_rendering_router.post(
    "/audit-dom",
    response_model=DomComplexityResponse,
    summary="Audit DOM tree complexity, maximum depth, node count, and WRS timeout risk",
    status_code=status.HTTP_200_OK,
)
async def audit_dom_endpoint(request: DomComplexityRequest) -> DomComplexityResponse:
    """Evaluates HTML document structure for maximum DOM depth, total node count, fanout, and redundant containers."""
    try:
        return DomRenderingEngine.audit_dom(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error during DOM audit for '%s': %s", request.url, e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error auditing DOM complexity for '%s': %s", request.url, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit DOM complexity.",
        )


@dom_rendering_router.post(
    "/audit-scripts",
    response_model=HydrationBudgetResponse,
    summary="Evaluate script loading semantics, third-party libraries, and hydration budgets",
    status_code=status.HTTP_200_OK,
)
async def audit_scripts_endpoint(request: HydrationBudgetRequest) -> HydrationBudgetResponse:
    """Evaluates JavaScript tags, render-blocking scripts, third-party tracking tags, and main-thread hydration time."""
    for field_name, value in (
        ("estimated_js_kb", request.estimated_js_kb),
        ("main_thread_budget_ms", request.main_thread_budget_ms),
    ):
        if value is not None and not math.isfinite(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Script audit parameter '{field_name}' must be a finite number.",
            )
    try:
        return DomRenderingEngine.audit_scripts(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error during script audit for '%s': %s", request.url, e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error evaluating hydration budget for '%s': %s", request.url, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to evaluate script hydration budget.",
        )


@dom_rendering_router.get(
    "/catalog",
    response_model=DomOptimizationCatalogResponse,
    summary="Retrieve authoritative standards and benchmarks for DOM size and JavaScript hydration",
    status_code=status.HTTP_200_OK,
)
async def get_catalog_endpoint() -> DomOptimizationCatalogResponse:
    """Returns official Google, Lighthouse, and Web Rendering Service thresholds for DOM complexity and hydration."""
    try:
        return DomRenderingEngine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving DOM optimization catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve DOM optimization catalog.",
        )
