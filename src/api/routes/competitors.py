"""
Competitor Diffing & SERP Structural Gap Analysis API Routes.
Part of the Enterprise SEO/GEO Framework (TASK-081).
"""

import logging
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, status

from src.api.competitor_diff_engine import CompetitorDiffEngine
from src.api.schemas import (
    CompetitorDiffReport,
    CompetitorDiffRequest,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.Competitors")
competitors_router = APIRouter(prefix="/api/v1/competitors", tags=["competitors"])


@competitors_router.post(
    "/diff",
    response_model=CompetitorDiffReport,
    summary="Benchmark target page against SERP competitors",
    description=(
        "Executes full structural, topical heading, word count, and schema diffing "
        "between candidate target page and top-ranking SERP competitors."
    ),
)
async def diff_competitors_endpoint(request: CompetitorDiffRequest) -> CompetitorDiffReport:
    """Benchmark target page against SERP competitors."""
    if not request.competitors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one competitor snapshot must be provided for diff analysis.",
        )

    try:
        report = CompetitorDiffEngine.diff_competitors(request)
        return report
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Competitor diff analysis failed: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to execute competitor diff analysis.",
        )


@competitors_router.get(
    "/rules",
    summary="Retrieve SERP competitor diffing benchmarks & rules",
    description="Exposes evaluation weights, thresholds, and scoring dimensions used in diff analysis.",
)
async def get_competitor_rules() -> Dict[str, Any]:
    """Exposes evaluation weights and benchmarking thresholds."""
    return {
        "scoring_weights": {
            "word_count_alignment": 25,
            "topical_subtopic_coverage": 35,
            "geo_feature_and_schema_parity": 25,
            "unique_informational_gain": 15,
        },
        "word_count_thresholds": {
            "deficit_threshold_pct": -20.0,
            "excess_threshold_pct": 40.0,
        },
        "heading_gap_thresholds": {
            "jaccard_cluster_similarity": 0.35,
            "target_coverage_similarity": 0.30,
            "unique_angle_similarity_ceiling": 0.20,
        },
        "feature_parity_thresholds": {
            "schema_adoption_inclusion_pct": 30.0,
            "faq_high_adoption_pct": 40.0,
            "tables_high_adoption_pct": 40.0,
        },
        "priority_levels": ["high", "medium", "low"],
        "benchmark_dimensions": [
            "Word Count Median & Delta",
            "Topical Subtopic Clustering",
            "Missing H2 Sections",
            "Unique Angle Extraction",
            "Schema.org Parity (FAQPage, HowTo, Article, Review)",
            "GEO Optimization Signals (BLUF, FAQ, Data Tables)",
        ],
    }
