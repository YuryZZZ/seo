"""FastAPI router for Faceted Navigation, Query Parameter Canonicalization & Crawl Budget Engine.
"""

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.canonical_engine import CanonicalEngine
from src.api.schemas import (
    UrlCanonicalizeRequest,
    UrlCanonicalizeResponse,
    FacetedClusterAnalysisRequest,
    FacetedClusterAnalysisResponse,
    CanonicalPolicyCatalogResponse,
)

logger = logging.getLogger(__name__)

canonical_router = APIRouter(prefix="/api/v1/canonical", tags=["Canonicalization & Facets"])
router = canonical_router


@canonical_router.post(
    "/canonicalize",
    response_model=UrlCanonicalizeResponse,
    status_code=status.HTTP_200_OK,
    summary="Canonicalize URL and enforce faceted navigation parameter policies",
    description="Sanitizes scheme/host, strips tracking parameters (UTM, click IDs, affiliate tags), enforces facet depth limits, and generates definitive rel='canonical' HTML & HTTP headers.",
)
async def canonicalize_url(request: UrlCanonicalizeRequest) -> UrlCanonicalizeResponse:
    """Canonicalize a single URL and evaluate parameter policies."""
    try:
        return CanonicalEngine.canonicalize_url(
            raw_url=request.url,
            allowed_indexable_facets=request.allowed_indexable_facets,
            max_indexable_facets=request.max_indexable_facets,
            default_param_values=request.default_param_values,
        )
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Validation error in URL canonicalization: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error in URL canonicalization: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to canonicalize URL.",
        )


@canonical_router.post(
    "/audit-cluster",
    response_model=FacetedClusterAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit URL cluster for crawl budget waste and combinatorial traps",
    description="Aggregates crawl paths, clusters duplicate variants by canonical target, calculates crawl budget waste percentage, and generates robots.txt Disallow directives.",
)
async def audit_faceted_cluster(request: FacetedClusterAnalysisRequest) -> FacetedClusterAnalysisResponse:
    """Audit batch of URLs for crawl budget waste and duplicate clusters."""
    try:
        return CanonicalEngine.audit_faceted_cluster(
            urls=request.urls,
            allowed_indexable_facets=request.allowed_indexable_facets,
            max_indexable_facets=request.max_indexable_facets,
        )
    except HTTPException:
        raise
    except ValueError as ve:
        logger.warning("Validation error in cluster audit: %s", ve)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        logger.error("Unexpected error in cluster audit: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit cluster.",
        )


@canonical_router.get(
    "/policies",
    response_model=CanonicalPolicyCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="Get parameter policy catalog and crawling best practices",
    description="Returns recognized tracking, session, sorting, and pagination parameters, standard category handling policies, and Google/Bing crawling best practices.",
)
async def get_canonical_policies() -> CanonicalPolicyCatalogResponse:
    """Retrieve catalog of query parameter policies and crawl recommendations."""
    try:
        return CanonicalEngine.get_catalog()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to retrieve canonical policies: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve parameter policies.",
        )
