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
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in PageRank simulation: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing PageRank simulation: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute internal PageRank simulation.",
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
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Validation error in orphan audit: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error("Error executing orphan audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute orphan page audit.",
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
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error retrieving PageRank catalog: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve internal PageRank catalog.",
        )
