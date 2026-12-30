"""FastAPI Router for Local SEO, NAP Consistency, Multi-Location Schema & Geo-Targeting Engine (TASK-109).

Exposes endpoints for auditing Name-Address-Phone consistency across directory citations,
synthesizing and validating Google-compliant Schema.org LocalBusiness JSON-LD markup,
evaluating geo-targeted landing page relevance and doorway page cannibalization,
and returning authoritative local search standards.
"""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

from src.api.local_seo_engine import LocalSeoEngine
from src.api.schemas import (
    LocalBusinessSchemaRequest,
    LocalBusinessSchemaResponse,
    LocalPageAuditRequest,
    LocalPageAuditResponse,
    LocalStandardsResponse,
    NAPAuditRequest,
    NAPAuditResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.LocalSeo")

router = APIRouter(
    prefix="/api/v1/local-seo",
    tags=["Local SEO & Multi-Location Engine"],
)

engine = LocalSeoEngine()


@router.post(
    "/audit-nap",
    response_model=NAPAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit NAP Consistency Across Directory Citations",
    description=(
        "Audits Name, Address, and Phone parity across citations (Google Business Profile, Yelp, Bing Places, Apple Maps). "
        "Normalizes phone formats (E.164 / domestic), standardizes street abbreviations, strips legal entity noise, "
        "and attributes discrepancies by severity."
    ),
)
async def audit_nap_endpoint(request: NAPAuditRequest) -> NAPAuditResponse:
    """Evaluate cross-directory NAP consistency against canonical master location."""
    try:
        canonical = request.canonical_location
        if not canonical.name or not canonical.name.strip():
            raise ValueError("canonical_location.name cannot be empty.")
        if not canonical.phone or not canonical.phone.strip():
            raise ValueError("canonical_location.phone cannot be empty.")
        if not canonical.address.street_address or not canonical.address.street_address.strip():
            raise ValueError("canonical_location.address.street_address cannot be empty.")
        if not canonical.address.locality or not canonical.address.locality.strip():
            raise ValueError("canonical_location.address.locality cannot be empty.")

        return engine.audit_nap_consistency(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in NAP audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error in NAP audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to complete NAP consistency audit.",
        )


@router.post(
    "/generate-schema",
    response_model=LocalBusinessSchemaResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate & Validate Schema.org LocalBusiness JSON-LD",
    description=(
        "Synthesizes standards-compliant Schema.org LocalBusiness and subtype structured data. "
        "Enforces PostalAddress and GeoCoordinates bounds, OpeningHoursSpecification, areaServed, "
        "and verifies Google Rich Results eligibility."
    ),
)
async def generate_schema_endpoint(
    request: LocalBusinessSchemaRequest,
) -> LocalBusinessSchemaResponse:
    """Synthesize and validate Schema.org LocalBusiness structured data."""
    try:
        if not request.name or not request.name.strip():
            raise ValueError("Business name cannot be empty.")
        if not request.url or not request.url.strip():
            raise ValueError("Business url cannot be empty.")
        if not request.telephone or not request.telephone.strip():
            raise ValueError("Business telephone cannot be empty.")
        if not request.address.street_address or not request.address.street_address.strip():
            raise ValueError("Business street address cannot be empty.")

        return engine.generate_local_business_schema(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in Schema.org LocalBusiness generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error in Schema.org LocalBusiness generation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate LocalBusiness structured data.",
        )


@router.post(
    "/audit-page",
    response_model=LocalPageAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit Geo-Targeted / Multi-Location Landing Page",
    description=(
        "Audits geo-targeted landing page for target city/state keyword placement (title, meta, H1, intro), "
        "evaluates local trust signals (NAP footer, map embed, schema, directions, landmarks), "
        "and computes doorway boilerplate cannibalization against other location pages."
    ),
)
async def audit_page_endpoint(request: LocalPageAuditRequest) -> LocalPageAuditResponse:
    """Evaluate local relevance, on-page signals, and doorway page duplication."""
    try:
        if not request.url or not request.url.strip():
            raise ValueError("Landing page url cannot be empty.")
        if not request.target_city or not request.target_city.strip():
            raise ValueError("target_city cannot be empty.")
        if not request.target_state or not request.target_state.strip():
            raise ValueError("target_state cannot be empty.")
        if not request.body_text or not request.body_text.strip():
            raise ValueError("body_text cannot be empty.")

        return engine.audit_local_landing_page(request)
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation error in local landing page audit: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error in local landing page audit: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to audit local landing page.",
        )


@router.get(
    "/standards",
    response_model=LocalStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authoritative Local SEO & Google Local Pack Standards",
    description="Returns Google Local 3-Pack ranking factors (relevance, distance, prominence), Schema.org rules, and multi-location guidelines.",
)
async def get_standards_endpoint() -> LocalStandardsResponse:
    """Retrieve authoritative Local SEO standards."""
    try:
        return engine.get_standards()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving local SEO standards: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve local SEO standards.",
        )
