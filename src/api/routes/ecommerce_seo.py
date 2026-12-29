"""FastAPI Router for Enterprise E-Commerce Product SEO & Merchant Center Free Listings."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from src.ecommerce_seo import EnterpriseEcommerceProductEngine
from src.api.schemas import (
    ProductSEOAuditRequest,
    ProductSEOAuditResponse,
    ProductSchemaGenerateRequest,
    ProductSchemaGenerateResponse,
    ProductStandardsResponse,
)

router = APIRouter(prefix="/api/v1/ecommerce", tags=["ecommerce-seo"])
_engine = EnterpriseEcommerceProductEngine()


@router.post(
    "/audit",
    response_model=ProductSEOAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit e-commerce product SEO and Merchant Center Free Listings readiness",
)
def audit_product_seo_endpoint(payload: ProductSEOAuditRequest) -> ProductSEOAuditResponse:
    """Evaluates product metadata, GS1 GTIN checksum, pricing integrity, shipping, returns, and reviews."""
    try:
        return _engine.audit_product_seo(payload)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/generate-schema",
    response_model=ProductSchemaGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize Schema.org Product or ProductGroup JSON-LD structured data",
)
def generate_product_schema_endpoint(payload: ProductSchemaGenerateRequest) -> ProductSchemaGenerateResponse:
    """Synthesizes compliant Schema.org Product or ProductGroup JSON-LD with Offer, Shipping, and Returns."""
    try:
        return _engine.generate_product_schema(
            request=payload.product_data,
            include_script_tag=payload.include_script_tag,
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get(
    "/standards",
    response_model=ProductStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authoritative Google Merchant Center and Product Rich Results standards",
)
def get_standards_catalog_endpoint() -> ProductStandardsResponse:
    """Returns authoritative technical specifications for Google Shopping, Rich Results, and GS1 GTINs."""
    try:
        return _engine.get_standards_catalog()
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
