"""
FastAPI Route Module for Internal Linking & Topic Cluster Architecture (TASK-082).
"""

import logging
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, status

from src.api.internal_link_engine import InternalLinkEngine
from src.api.schemas import InternalLinkRequest, InternalLinkResponse

logger = logging.getLogger("SEO_GEO_Framework.Routes.InternalLinks")
links_router = APIRouter(
    prefix="/api/v1/links",
    tags=["Internal Linking & Topic Clusters"],
)


@links_router.post(
    "/recommendations",
    response_model=InternalLinkResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Bidirectional Internal Link Recommendations & Cluster Analysis",
    description=(
        "Analyzes a target candidate page against a site's page corpus to identify "
        "high-relevance outgoing links, incoming backlink equity opportunities, "
        "diversified anchor texts, and topic cluster (Pillar/Spoke) role."
    ),
)
async def get_internal_link_recommendations(
    request: InternalLinkRequest,
) -> InternalLinkResponse:
    """Generate bidirectional link recommendations and topic cluster classification."""
    try:
        return InternalLinkEngine.recommend_links(request)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Internal link analysis failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal link analysis failed.",
        ) from exc


@links_router.get(
    "/rules",
    status_code=status.HTTP_200_OK,
    summary="Get Internal Linking Standards & Anchor Text Distribution Rules",
    description="Returns recommended link densities, anchor text diversity ratios, and cluster hierarchy rules.",
)
async def get_internal_linking_rules() -> Dict[str, Any]:
    """Expose internal link density benchmarks and anchor text diversity rules."""
    return {
        "link_density_standards": {
            "rate_per_1000_words": "2 to 5 internal links",
            "minimum_spacing_words": 150,
            "maximum_density_pct": "1.0% of total word count",
        },
        "anchor_text_diversity_targets": {
            "exact_match_target_pct": 20.0,
            "partial_match_target_pct": 50.0,
            "semantic_phrase_target_pct": 30.0,
            "over_optimization_warning_threshold_pct": 40.0,
        },
        "topic_cluster_architecture": {
            "pillar_hub": "Broad short-head query, links out to 5-15 focused spoke subpages",
            "spoke": "Specific long-tail query, links back to primary pillar and related sibling spokes",
            "supporting": "Tactical or auxiliary guide, links to closest topical spoke",
            "orphan_prevention": "Every published page must receive at least 2 incoming internal links",
        },
    }
