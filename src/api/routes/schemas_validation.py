"""
FastAPI Router for Schema.org Validation & GEO Knowledge Graph Enrichment (TASK-083).
"""

from typing import Any, Dict
from fastapi import APIRouter, HTTPException, status

from src.api.schemas import (
    SchemaEnrichmentRequest,
    SchemaEnrichmentResponse,
    SchemaValidationReport,
    SchemaValidationRequest,
)
from src.api.schema_validator import SCHEMA_CATALOG, SchemaValidatorEngine

schemas_router = APIRouter(prefix="/api/v1/schemas", tags=["Schema Validation & GEO Knowledge Graph"])


@schemas_router.post(
    "/validate",
    response_model=SchemaValidationReport,
    status_code=status.HTTP_200_OK,
    summary="Validate Schema.org JSON-LD or @graph knowledge graph",
)
def validate_schema(request: SchemaValidationRequest) -> SchemaValidationReport:
    """
    Validate single entity or multi-node @graph JSON-LD structured data against
    Schema.org and Google Rich Result specifications.
    Calculates GEO Entity Confidence Score and optionally returns auto-remediated schema.
    """
    return SchemaValidatorEngine.validate(request)


@schemas_router.post(
    "/enrich",
    response_model=SchemaEnrichmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Enrich base schema with authoritative E-E-A-T entity graphs",
)
def enrich_schema(request: SchemaEnrichmentRequest) -> SchemaEnrichmentResponse:
    """
    Enrich minimal Schema.org structured data with E-E-A-T entity graph nodes
    (Author Person with sameAs, Publisher Organization with logo, BreadcrumbList).
    Returns before-and-after GEO Entity Confidence Scores.
    """
    try:
        return SchemaValidatorEngine.enrich_schema(request)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Schema enrichment failed: {str(exc)}",
        ) from exc


@schemas_router.get(
    "/catalog",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Get Schema.org catalog specifications and GEO scoring rules",
)
def get_schema_catalog() -> Dict[str, Any]:
    """Retrieve full catalog of supported schema types, required & recommended fields, and GEO scoring guide."""
    return {
        "catalog_types_count": len(SCHEMA_CATALOG),
        "supported_types": SCHEMA_CATALOG,
        "geo_scoring_breakdown": {
            "syntax_and_required_fields": "40 points (10 pt penalty per validation error)",
            "eeat_entity_linkage": "35 points (Author sameAs: 15 pts, Publisher logo: 10 pts, BreadcrumbList: 5 pts, knowsAbout/sameAs: 5 pts)",
            "freshness_and_canonical": "25 points (datePublished: 10 pts, dateModified: 10 pts, canonical URL: 5 pts)",
            "total_max_score": 100.0,
        },
        "best_practices": [
            "Always include explicit dateModified in ISO 8601 format to signal content freshness to GEO engines.",
            "Connect Author entities with sameAs links pointing to verified Wikidata, Wikipedia, GitHub, or LinkedIn profiles.",
            "Nest entities in an interconnected @graph rather than isolated standalone scripts.",
        ],
    }
