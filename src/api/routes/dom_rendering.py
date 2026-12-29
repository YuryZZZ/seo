"""
FastAPI router for JavaScript Rendering Budget, Dynamic Hydration & DOM Depth Optimization (TASK-100).

Provides endpoints for:
- DOM tree complexity, maximum depth, node count, and fanout analysis
- JavaScript hydration and main-thread execution budget modeling
- Authoritative standards, WRS timeout benchmarks, and best practices catalog
"""

import logging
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
    except ValueError as e:
        logger.warning(f"Validation error during DOM audit for '{request.url}': {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error auditing DOM complexity for '{request.url}': {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to audit DOM complexity: {str(e)}",
        )


@dom_rendering_router.post(
    "/audit-scripts",
    response_model=HydrationBudgetResponse,
    summary="Evaluate script loading semantics, third-party libraries, and hydration budgets",
    status_code=status.HTTP_200_OK,
)
async def audit_scripts_endpoint(request: HydrationBudgetRequest) -> HydrationBudgetResponse:
    """Evaluates JavaScript tags, render-blocking scripts, third-party tracking tags, and main-thread hydration time."""
    try:
        return DomRenderingEngine.audit_scripts(request)
    except ValueError as e:
        logger.warning(f"Validation error during script audit for '{request.url}': {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error evaluating hydration budget for '{request.url}': {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to evaluate script hydration budget: {str(e)}",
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
    except Exception as e:
        logger.error(f"Error retrieving DOM optimization catalog: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve DOM optimization catalog: {str(e)}",
        )
