"""FastAPI Router for Internal PageRank, Crawl Depth & Link Equity Simulation (TASK-101).

Exposes endpoints for running graph simulations, detecting orphaned pages,
and retrieving the authoritative link equity standards catalog.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.pagerank_engine import PageRankEngine
from src.api.schemas import (
    OrphanAuditRequest,
    OrphanAuditResponse,
    PageRankCatalogResponse,
    PageRankSimulationRequest,
    PageRankSimulationResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.PageRank")

router = APIRouter(
    prefix="/api/v1/internal-pagerank",
    tags=["Internal PageRank & Crawl Depth"],
)


@router.post(
    "/simulate",
    response_model=PageRankSimulationResponse,
    status_code=status.HTTP_200_OK,
    summary="Simulate Internal PageRank & Crawl Depth",
    description=(
        "Executes a directed graph power-iteration PageRank simulation and BFS shortest-path "
        "crawl depth analysis across domain pages and internal link relationships."
    ),
)
async def simulate_internal_pagerank_endpoint(
    request: PageRankSimulationRequest,
) -> PageRankSimulationResponse:
    """Run PageRank graph simulation and crawl depth analysis."""
    try:
        if not request.seed_url or not request.seed_url.strip():
            raise ValueError("Seed URL cannot be empty.")
        if not request.pages:
            raise ValueError("Pages list cannot be empty.")

        return PageRankEngine.simulate_pagerank(request)
    except ValueError as e:
        logger.warning(f"Validation error in PageRank simulation: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing PageRank simulation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to execute internal PageRank simulation: {str(e)}",
        )


@router.post(
    "/audit-orphans",
    response_model=OrphanAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Domain for Orphan & Starved Pages",
    description=(
        "Evaluates the domain's internal link graph to identify true orphan pages (unreachable from seed) "
        "and near-orphan pages (1 inbound link at depth >= 4) with a composite crawl health score."
    ),
)
async def audit_orphans_endpoint(
    request: OrphanAuditRequest,
) -> OrphanAuditResponse:
    """Run dedicated orphan and crawl depth architecture audit."""
    try:
        if not request.seed_url or not request.seed_url.strip():
            raise ValueError("Seed URL cannot be empty.")
        if not request.pages:
            raise ValueError("Pages list cannot be empty.")

        return PageRankEngine.audit_orphans(request)
    except ValueError as e:
        logger.warning(f"Validation error in orphan audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error executing orphan audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to execute orphan page audit: {str(e)}",
        )


@router.get(
    "/catalog",
    response_model=PageRankCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Internal PageRank Standards Catalog",
    description="Retrieves damping factor formulas, Lighthouse crawl depth benchmarks, and internal link distribution best practices.",
)
async def get_pagerank_catalog_endpoint() -> PageRankCatalogResponse:
    """Retrieve PageRank and crawl depth standards catalog."""
    try:
        return PageRankEngine.get_catalog()
    except Exception as e:
        logger.error(f"Error retrieving PageRank catalog: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve internal PageRank catalog: {str(e)}",
        )
