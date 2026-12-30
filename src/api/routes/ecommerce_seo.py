"""FastAPI Router for Enterprise E-Commerce Product SEO & Merchant Center Free Listings."""

from __future__ import annotations

import logging
import math
import re
from fastapi import APIRouter, HTTPException, status

from src.ecommerce_seo import EnterpriseEcommerceProductEngine
from src.api.schemas import (
    ProductSEOAuditRequest,
    ProductSEOAuditResponse,
    ProductSchemaGenerateRequest,
    ProductSchemaGenerateResponse,
    ProductStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.EcommerceSEO")
router = APIRouter(prefix="/api/v1/ecommerce", tags=["ecommerce-seo"])
_engine = EnterpriseEcommerceProductEngine()

_SENSITIVE_DETAIL_RE = re.compile(
    r"(?:password|secret|token|api[_-]?key|bearer\s+|traceback\s*\(|file\s+\"|sk-[a-z0-9_-]{8,}|aiza[0-9a-z_-]{12,})",
    re.IGNORECASE,
)


def _sanitize_error_detail(exc: Exception, fallback: str) -> str:
    raw = str(exc or "").strip()
    if not raw or _SENSITIVE_DETAIL_RE.search(raw):
        return fallback
    return raw


def _ensure_finite_product_floats(product: ProductSEOAuditRequest) -> None:
    if not math.isfinite(product.price):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Product price must be a finite number.",
        )
    if product.rating_value is not None and not math.isfinite(product.rating_value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Product rating_value must be a finite number.",
        )
    if product.shipping is not None and not math.isfinite(product.shipping.shipping_rate):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Shipping rate must be a finite number.",
        )
    for review in product.reviews or []:
        if not math.isfinite(review.review_rating):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Review rating must be a finite number.",
            )
    for variant in product.variants or []:
        if not math.isfinite(variant.price):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Variant price must be a finite number.",
            )


@router.post(
    "/audit",
    response_model=ProductSEOAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit e-commerce product SEO and Merchant Center Free Listings readiness",
)
def audit_product_seo_endpoint(payload: ProductSEOAuditRequest) -> ProductSEOAuditResponse:
    """Evaluates product metadata, GS1 GTIN checksum, pricing integrity, shipping, returns, and reviews."""
    _ensure_finite_product_floats(payload)
    try:
        return _engine.audit_product_seo(payload)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to audit product SEO: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to audit product SEO."),
        )


@router.post(
    "/generate-schema",
    response_model=ProductSchemaGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize Schema.org Product or ProductGroup JSON-LD structured data",
)
def generate_product_schema_endpoint(payload: ProductSchemaGenerateRequest) -> ProductSchemaGenerateResponse:
    """Synthesizes compliant Schema.org Product or ProductGroup JSON-LD with Offer, Shipping, and Returns."""
    _ensure_finite_product_floats(payload.product_data)
    try:
        return _engine.generate_product_schema(
            request=payload.product_data,
            include_script_tag=payload.include_script_tag,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to generate product schema: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to generate product schema."),
        )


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
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to retrieve product standards: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Failed to retrieve product standards."),
        )
