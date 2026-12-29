"""
Comprehensive Unit & Integration Test Suite for Enterprise E-Commerce Product SEO,
Merchant Center Free Listings & Schema Engine (TASK-120).

Ensures 100% statement coverage across:
- src/ecommerce_seo.py
- src/api/routes/ecommerce_seo.py
"""

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.ecommerce_seo import EnterpriseEcommerceProductEngine
from src.api.routes.ecommerce_seo import router as ecommerce_seo_router
from src.api.schemas import (
    GTINValidationResult,
    ItemCondition,
    ProductAvailability,
    ProductReviewInput,
    ProductReturnPolicyInput,
    ProductSEOAuditRequest,
    ProductSEOAuditResponse,
    ProductSEOReadinessTier,
    ProductSchemaGenerateRequest,
    ProductSchemaGenerateResponse,
    ProductShippingInput,
    ProductStandardsResponse,
    ProductTitleAuditResult,
    ProductVariantInput,
    ReturnFeesEnumeration,
    ReturnPolicyCategory,
)

app = FastAPI()
app.include_router(ecommerce_seo_router)
client = TestClient(app)


# ==============================================================================
# Unit Tests: GS1 GTIN Modulo-10 Checksum Algorithm
# ==============================================================================

def test_gtin_validation_empty_and_whitespace():
    engine = EnterpriseEcommerceProductEngine()
    
    res1 = engine.validate_gtin("")
    assert res1.is_valid is False
    assert res1.format_type == "INVALID"
    assert "Empty or whitespace" in res1.issues[0]

    res2 = engine.validate_gtin("   ")
    assert res2.is_valid is False
    assert res2.format_type == "INVALID"

    res3 = engine.validate_gtin(None)
    assert res3.is_valid is False


def test_gtin_validation_non_numeric():
    engine = EnterpriseEcommerceProductEngine()
    res = engine.validate_gtin("03600029145A")
    assert res.is_valid is False
    assert res.format_type == "INVALID"
    assert "non-numeric" in res.issues[0]


def test_gtin_validation_invalid_lengths():
    engine = EnterpriseEcommerceProductEngine()
    
    # 5 digits
    res1 = engine.validate_gtin("12345")
    assert res1.is_valid is False
    assert "Invalid GTIN length 5" in res1.issues[0]

    # 10 digits
    res2 = engine.validate_gtin("1234567890")
    assert res2.is_valid is False
    assert "Invalid GTIN length 10" in res2.issues[0]


def test_gtin_8_validation():
    engine = EnterpriseEcommerceProductEngine()
    
    # Valid GTIN-8: 01234565
    res_valid = engine.validate_gtin("01234565")
    assert res_valid.is_valid is True
    assert res_valid.format_type == "GTIN-8"
    assert res_valid.check_digit == 5
    assert res_valid.actual_digit == 5
    assert len(res_valid.issues) == 0

    # Invalid GTIN-8 checksum
    res_invalid = engine.validate_gtin("01234569")
    assert res_invalid.is_valid is False
    assert res_invalid.format_type == "GTIN-8"
    assert res_invalid.check_digit == 5
    assert res_invalid.actual_digit == 9
    assert "Checksum mismatch" in res_invalid.issues[0]


def test_gtin_12_upc_validation():
    engine = EnterpriseEcommerceProductEngine()
    
    # Valid UPC-A: 036000291452
    res_valid = engine.validate_gtin("036000291452")
    assert res_valid.is_valid is True
    assert res_valid.format_type == "GTIN-12 (UPC)"
    assert res_valid.check_digit == 2
    assert res_valid.actual_digit == 2

    # Formatted with hyphens and spaces
    res_formatted = engine.validate_gtin("036-000 291-452")
    assert res_formatted.is_valid is True
    assert res_formatted.format_type == "GTIN-12 (UPC)"

    # Invalid checksum
    res_invalid = engine.validate_gtin("036000291450")
    assert res_invalid.is_valid is False
    assert "Checksum mismatch" in res_invalid.issues[0]


def test_gtin_13_ean_validation():
    engine = EnterpriseEcommerceProductEngine()
    
    # Valid EAN-13: 9780141036144
    res_valid = engine.validate_gtin("9780141036144")
    assert res_valid.is_valid is True
    assert res_valid.format_type == "GTIN-13 (EAN)"
    assert res_valid.check_digit == 4
    assert res_valid.actual_digit == 4

    # Invalid checksum
    res_invalid = engine.validate_gtin("9780141036140")
    assert res_invalid.is_valid is False


def test_gtin_14_validation():
    engine = EnterpriseEcommerceProductEngine()
    
    # Valid GTIN-14: 10012345678902
    res_valid = engine.validate_gtin("10012345678902")
    assert res_valid.is_valid is True
    assert res_valid.format_type == "GTIN-14"
    assert res_valid.check_digit == 2

    # Invalid checksum
    res_invalid = engine.validate_gtin("10012345678905")
    assert res_invalid.is_valid is False


# ==============================================================================
# Unit Tests: Product Title Quality & SEO Audit
# ==============================================================================

def test_title_audit_clean_optimal():
    engine = EnterpriseEcommerceProductEngine()
    res = engine.audit_product_title("ErgoMax Pro Ergonomic Mesh Office Chair with Lumbar Support", brand="ErgoMax")
    assert res.score >= 90.0
    assert res.has_brand is True
    assert res.has_promotional_spam is False
    assert res.is_all_caps is False
    assert len(res.recommendations) == 0


def test_title_audit_short_and_missing_brand():
    engine = EnterpriseEcommerceProductEngine()
    res = engine.audit_product_title("Office Chair", brand="Steelcase")
    assert res.score < 60.0
    assert res.has_brand is False
    assert any("too brief" in r for r in res.recommendations)
    assert any("Steelcase" in r for r in res.recommendations)
    assert res.optimized_title.startswith("Steelcase Office Chair")


def test_title_audit_excessive_length():
    engine = EnterpriseEcommerceProductEngine()
    long_title = "BrandX " + "Super Deluxe Ergonomic Office Chair With Lumbar Cushion And Armrests " * 3
    res = engine.audit_product_title(long_title, brand="BrandX")
    assert any("exceeds 150 characters" in r for r in res.recommendations)
    assert len(res.optimized_title) <= 150
    assert res.optimized_title.endswith("...")


def test_title_audit_promotional_spam_and_all_caps():
    engine = EnterpriseEcommerceProductEngine()
    title = "ERGOMAX CHAIR FREE SHIPPING BUY NOW BEST PRICE TODAY SALE"
    res = engine.audit_product_title(title, brand="ErgoMax")
    assert res.has_promotional_spam is True
    assert res.is_all_caps is True
    assert any("promotional phrasing" in r for r in res.recommendations)
    assert any("ALL CAPS" in r for r in res.recommendations)
    assert not res.optimized_title.isupper()
    assert "Free Shipping" not in res.optimized_title


def test_title_audit_no_brand_provided():
    engine = EnterpriseEcommerceProductEngine()
    res = engine.audit_product_title("Ergonomic Mesh Office Chair with Adjustable Armrests", brand=None)
    assert res.has_brand is False
    assert not any("Include brand name" in r for r in res.recommendations)


# ==============================================================================
# Unit Tests: Factor Audits (Metadata, Pricing, Fulfillment, Reviews, Identifiers)
# ==============================================================================

def test_audit_core_metadata_variations():
    engine = EnterpriseEcommerceProductEngine()
    
    # Thin description + no images + no brand
    req_thin = ProductSEOAuditRequest(
        name="Chair",
        description="Just a chair.",
        brand=None,
        price=199.99,
        image_urls=[],
    )
    title_audit = engine.audit_product_title(req_thin.name, req_thin.brand)
    score_thin, warns_thin = engine.audit_core_metadata(req_thin, title_audit)
    assert score_thin < 50.0
    assert any("too thin" in w for w in warns_thin)
    assert any("Missing brand" in w for w in warns_thin)
    assert any("Missing product image" in w for w in warns_thin)

    # Excessively long description + 1 image
    req_long = ProductSEOAuditRequest(
        name="ErgoMax Pro Ergonomic Mesh Office Chair with Lumbar Support",
        description="A" * 3500,
        brand="ErgoMax",
        price=299.99,
        image_urls=["https://example.com/chair.jpg"],
    )
    title_audit_long = engine.audit_product_title(req_long.name, req_long.brand)
    score_long, warns_long = engine.audit_core_metadata(req_long, title_audit_long)
    assert any("excessively long" in w for w in warns_long)
    assert any("Only 1 product image" in w for w in warns_long)


def test_audit_pricing_and_offers_variations():
    engine = EnterpriseEcommerceProductEngine()

    # Invalid price + invalid currency + invalid availability format + past expiration
    req_invalid = ProductSEOAuditRequest(
        name="Sample Product",
        description="A comprehensive product description that easily exceeds 100 characters in length.",
        price=-10.0,
        price_currency="XYZ",
        availability=ProductAvailability.IN_STOCK,
        price_valid_until="2020-01-01",
    )
    score_inv, warns_inv = engine.audit_pricing_and_offers(req_invalid)
    assert score_inv < 40.0
    assert any("Invalid offer price" in w for w in warns_inv)
    assert any("XYZ" in w for w in warns_inv)
    assert any("is in the past" in w for w in warns_inv)

    # Malformed priceValidUntil date
    req_bad_date = ProductSEOAuditRequest(
        name="Sample Product",
        description="A comprehensive product description that easily exceeds 100 characters in length.",
        price=99.0,
        price_currency="USD",
        price_valid_until="not-a-date",
    )
    score_bad_date, warns_bad_date = engine.audit_pricing_and_offers(req_bad_date)
    assert any("Invalid priceValidUntil format" in w for w in warns_bad_date)

    # Missing priceValidUntil
    req_no_date = ProductSEOAuditRequest(
        name="Sample Product",
        description="A comprehensive product description that easily exceeds 100 characters in length.",
        price=99.0,
        price_currency="USD",
        price_valid_until=None,
    )
    score_no_date, warns_no_date = engine.audit_pricing_and_offers(req_no_date)
    assert any("Missing priceValidUntil date" in w for w in warns_no_date)

    # Non-schema.org availability string (via mock attribute)
    class FakeAvailability:
        value = "in-stock-local"
    req_bad_avail = ProductSEOAuditRequest(
        name="Sample Product",
        description="A comprehensive product description that easily exceeds 100 characters in length.",
        price=99.0,
        price_currency="USD",
    )
    req_bad_avail.availability = FakeAvailability() # type: ignore
    score_bad_avail, warns_bad_avail = engine.audit_pricing_and_offers(req_bad_avail)
    assert any("does not use official Schema.org" in w for w in warns_bad_avail)


def test_audit_merchant_fulfillment_variations():
    engine = EnterpriseEcommerceProductEngine()

    # None shipping and return policy
    score_none, warns_none = engine.audit_merchant_fulfillment(None, None)
    assert score_none < 20.0
    assert any("Missing shipping details" in w for w in warns_none)
    assert any("Missing merchantReturnPolicy" in w for w in warns_none)

    # Shipping with transit and handling issues + negative rate
    shipping_bad = ProductShippingInput(
        shipping_rate=0.0,
        min_transit_days=5,
        max_transit_days=2, # max < min
        min_handling_days=2,
        max_handling_days=1, # max < min
    )
    shipping_bad.shipping_rate = -5.0 # bypass validation for negative branch test

    return_bad = ProductReturnPolicyInput(
        return_policy_category=ReturnPolicyCategory.FINITE_WINDOW,
        merchant_return_days=7, # < 14 days
    )
    return_bad.return_shipping_fee = -2.0

    score_bad, warns_bad = engine.audit_merchant_fulfillment(shipping_bad, return_bad)
    assert any("max_transit_days cannot be less" in w for w in warns_bad)
    assert any("max_handling_days cannot be less" in w for w in warns_bad)
    assert any("shipping_rate cannot be negative" in w for w in warns_bad)
    assert any("under 14 days" in w for w in warns_bad)
    assert any("return_shipping_fee cannot be negative" in w for w in warns_bad)


def test_audit_social_proof_variations():
    engine = EnterpriseEcommerceProductEngine()

    # Neither ratings nor reviews
    score_none, warns_none = engine.audit_social_proof(None, None, [])
    assert score_none == 50.0
    assert "No ratings or customer reviews" in warns_none[0]

    # Out-of-range ratingValue + missing review_count
    score_oor, warns_oor = engine.audit_social_proof(6.5, None, [])
    assert any("out of range" in w for w in warns_oor)
    assert any("without a valid positive reviewCount" in w for w in warns_oor)

    # review_count without rating_value
    score_rev_only, warns_rev_only = engine.audit_social_proof(None, 45, [])
    assert any("without an average ratingValue" in w for w in warns_rev_only)

    # Individual review validation: invalid rating and missing author
    rev_valid = ProductReviewInput(author="Alice", review_rating=4.8, review_body="Great!")
    rev_invalid = ProductReviewInput(author="Bob", review_rating=4.0, review_body="Out of bounds rating")
    rev_invalid.author = ""
    rev_invalid.review_rating = 6.0
    bad_reviews = [rev_valid, rev_invalid]
    score_revs, warns_revs = engine.audit_social_proof(4.8, 2, bad_reviews)
    assert any("invalid rating" in w for w in warns_revs)
    assert any("missing an author name" in w for w in warns_revs)


def test_audit_identifiers_variations():
    engine = EnterpriseEcommerceProductEngine()

    # Valid GTIN + brand
    gtin_valid = engine.validate_gtin("036000291452")
    score1, warns1 = engine.audit_identifiers("Kleenex", gtin_valid, "MPN-101", "SKU-202")
    assert score1 == 100.0
    assert len(warns1) == 0

    # Valid GTIN without brand
    score2, warns2 = engine.audit_identifiers(None, gtin_valid, "MPN-101", "SKU-202")
    assert score2 == 85.0
    assert any("brand name is missing" in w for w in warns2)

    # Brand + MPN without valid GTIN
    score3, warns3 = engine.audit_identifiers("BrandX", None, "MPN-999", "SKU-111")
    assert score3 == 75.0
    assert any("Falling back to Brand + MPN" in w for w in warns3)

    # Brand only without GTIN or MPN
    score4, warns4 = engine.audit_identifiers("BrandX", None, None, "SKU-111")
    assert score4 == 50.0
    assert any("Insufficient product identifiers" in w for w in warns4)

    # Neither brand, mpn, nor gtin, and no sku
    score5, warns5 = engine.audit_identifiers(None, None, None, None)
    assert score5 < 15.0
    assert any("Critical: No GTIN, Brand, or MPN" in w for w in warns5)
    assert any("Missing internal SKU" in w for w in warns5)

    # Invalid GTIN provided
    gtin_invalid = engine.validate_gtin("036000291450")
    score6, warns6 = engine.audit_identifiers("BrandX", gtin_invalid, "MPN-123", "SKU-123")
    assert any("Checksum mismatch" in w for w in warns6)


# ==============================================================================
# Unit Tests: Full Composite Audit & Readiness Tiers
# ==============================================================================

def test_audit_product_seo_optimal():
    engine = EnterpriseEcommerceProductEngine()

    req = ProductSEOAuditRequest(
        name="ErgoMax Pro Ergonomic Mesh Office Chair with Lumbar Support",
        description="Premium high-performance ergonomic executive mesh chair featuring adjustable 4D armrests, breathable mesh back, and active lumbar support for all-day comfort.",
        brand="ErgoMax",
        sku="EM-PRO-CHR-01",
        gtin="036000291452",
        mpn="MPN-EM-PRO",
        price=349.99,
        price_currency="USD",
        availability=ProductAvailability.IN_STOCK,
        item_condition=ItemCondition.NEW,
        price_valid_until="2099-12-31",
        image_urls=[
            "https://example.com/img1.jpg",
            "https://example.com/img2.jpg",
            "https://example.com/img3.jpg",
        ],
        category="Home & Garden > Office Furniture > Office Chairs",
        rating_value=4.8,
        review_count=124,
        reviews=[
            ProductReviewInput(
                author="John Doe",
                review_rating=5.0,
                review_body="The best chair I have ever owned for my home office.",
                date_published="2026-08-15",
            )
        ],
        shipping=ProductShippingInput(
            shipping_rate=0.0,
            shipping_currency="USD",
            shipping_destination_country="US",
            min_transit_days=1,
            max_transit_days=3,
        ),
        return_policy=ProductReturnPolicyInput(
            applicable_country="US",
            return_policy_category=ReturnPolicyCategory.FINITE_WINDOW,
            merchant_return_days=30,
            return_fees=ReturnFeesEnumeration.FREE_RETURN,
        ),
    )

    audit = engine.audit_product_seo(req)
    assert audit.composite_score >= 85.0
    assert audit.readiness_tier == ProductSEOReadinessTier.OPTIMAL
    assert audit.merchant_center_eligible is True
    assert audit.rich_result_eligible is True
    assert audit.gtin_validation is not None and audit.gtin_validation.is_valid is True


def test_audit_product_seo_degraded_and_critical():
    engine = EnterpriseEcommerceProductEngine()

    # Critical request
    req_crit = ProductSEOAuditRequest(
        name="CHAIR SALE",
        description="Short.",
        brand=None,
        price=-1.0,
        price_currency="ZZZ",
        image_urls=[],
    )
    audit_crit = engine.audit_product_seo(req_crit)
    assert audit_crit.composite_score < 50.0
    assert audit_crit.readiness_tier == ProductSEOReadinessTier.CRITICAL
    assert audit_crit.merchant_center_eligible is False
    assert len(audit_crit.prioritized_recommendations) > 0


def test_audit_product_seo_acceptable_and_recommendations():
    engine = EnterpriseEcommerceProductEngine()

    req_acc = ProductSEOAuditRequest(
        name="BrandX Ergonomic Office Chair with Adjustable Lumbar Cushion",
        description="A solid comfortable desk chair engineered for daily office productivity, featuring sturdy dual-wheel casters and responsive pneumatic height adjustment.",
        brand="BrandX",
        sku="BX-01",
        price=199.99,
        price_currency="USD",
        image_urls=["https://example.com/img1.jpg", "https://example.com/img2.jpg"],
        shipping=ProductShippingInput(shipping_rate=15.0),
        return_policy=ProductReturnPolicyInput(merchant_return_days=30),
    )
    audit_acc = engine.audit_product_seo(req_acc)
    assert audit_acc.readiness_tier in (ProductSEOReadinessTier.ACCEPTABLE, ProductSEOReadinessTier.DEGRADED)
    assert any("GTIN" in r for r in audit_acc.prioritized_recommendations)


# ==============================================================================
# Unit Tests: Schema.org Product & ProductGroup Generation
# ==============================================================================

def test_generate_product_schema_single_product():
    engine = EnterpriseEcommerceProductEngine()

    req = ProductSEOAuditRequest(
        name="ErgoMax Pro Ergonomic Mesh Office Chair",
        description="High-end ergonomic mesh chair with adaptive lumbar support.",
        brand="ErgoMax",
        sku="SKU-CHAIR-1",
        gtin="9780141036144", # GTIN-13
        mpn="MPN-EM-01",
        price=299.99,
        price_currency="USD",
        availability=ProductAvailability.IN_STOCK,
        item_condition=ItemCondition.NEW,
        price_valid_until="2099-12-31",
        image_urls=["https://example.com/chair.jpg"],
        category="Office Furniture",
        rating_value=4.9,
        review_count=85,
        reviews=[
            ProductReviewInput(
                author="Sarah Smith",
                review_rating=5.0,
                review_body="Outstanding quality and comfort.",
                date_published="2026-07-20",
            )
        ],
        shipping=ProductShippingInput(shipping_rate=0.0),
        return_policy=ProductReturnPolicyInput(
            merchant_return_days=30,
            return_fees=ReturnFeesEnumeration.RETURN_SHIPPING_FEES,
            return_shipping_fee=9.99,
        ),
    )

    res = engine.generate_product_schema(req, include_script_tag=True)
    assert res.schema_type == "Product"
    assert res.schema_payload["@context"] == "https://schema.org"
    assert res.schema_payload["@type"] == "Product"
    assert res.schema_payload["name"] == req.name
    assert res.schema_payload["gtin13"] == "9780141036144"
    assert "offers" in res.schema_payload
    assert "shippingDetails" in res.schema_payload["offers"]
    assert "hasMerchantReturnPolicy" in res.schema_payload["offers"]
    assert res.schema_payload["offers"]["hasMerchantReturnPolicy"]["returnShippingFeesAmount"]["value"] == 9.99
    assert "aggregateRating" in res.schema_payload
    assert "review" in res.schema_payload
    assert "<script type=\"application/ld+json\">" in res.formatted_snippet
    assert "Shipping Delivery Time" in res.rich_result_features


def test_generate_product_schema_without_script_tag():
    engine = EnterpriseEcommerceProductEngine()

    req = ProductSEOAuditRequest(
        name="Basic Widget",
        description="A simple widget description exceeding one hundred characters easily for proper schema testing.",
        price=49.99,
    )
    res = engine.generate_product_schema(req, include_script_tag=False)
    assert not res.formatted_snippet.startswith("<script")
    assert res.schema_type == "Product"


def test_generate_product_schema_product_group_variants():
    engine = EnterpriseEcommerceProductEngine()

    req = ProductSEOAuditRequest(
        name="ErgoMax Pro Ergonomic Desk Chair Multi-Variant",
        description="The multi-color multi-size ergonomic workstation chair designed for modern office teams.",
        brand="ErgoMax",
        price=299.99,
        variants=[
            ProductVariantInput(
                name="ErgoMax Pro - Black / Medium",
                sku="EM-BLK-M",
                gtin="036000291452",
                price=299.99,
                color="Black",
                size="Medium",
                material="Mesh",
                image_url="https://example.com/black-m.jpg",
            ),
            ProductVariantInput(
                name="ErgoMax Pro - Grey / Large",
                sku="EM-GRY-L",
                gtin="01234565",
                price=329.99,
                color="Grey",
                size="Large",
                material="Mesh",
                image_url="https://example.com/grey-l.jpg",
            ),
            ProductVariantInput(
                name="ErgoMax Pro - Basic",
                price=279.99,
            ),
        ],
    )

    res = engine.generate_product_schema(req, include_script_tag=True)
    assert res.schema_type == "ProductGroup"
    assert res.schema_payload["@type"] == "ProductGroup"
    assert "variesBy" in res.schema_payload
    assert "https://schema.org/color" in res.schema_payload["variesBy"]
    assert "https://schema.org/size" in res.schema_payload["variesBy"]
    assert "https://schema.org/material" in res.schema_payload["variesBy"]
    assert len(res.schema_payload["hasVariant"]) == 3
    assert res.schema_payload["hasVariant"][0]["gtin12"] == "036000291452"
    assert res.schema_payload["hasVariant"][1]["gtin8"] == "01234565"


def test_generate_product_schema_gtin_14():
    engine = EnterpriseEcommerceProductEngine()

    req = ProductSEOAuditRequest(
        name="Bulk Master Carton",
        description="Wholesale master shipping pack containing twenty-four retail packages of ergonomic accessories.",
        brand="ErgoMax",
        gtin="10012345678902", # GTIN-14
        price=999.00,
    )
    res = engine.generate_product_schema(req)
    assert res.schema_payload["gtin14"] == "10012345678902"


# ==============================================================================
# Unit Tests: Standards Catalog
# ==============================================================================

def test_standards_catalog():
    engine = EnterpriseEcommerceProductEngine()
    catalog = engine.get_standards_catalog()
    assert isinstance(catalog, ProductStandardsResponse)
    assert "Google Search Central" in catalog.rich_results_spec["search_engine"]
    assert "GS1" in catalog.gtin_standards["standards_organization"]
    assert "ProductGroup" in catalog.variant_group_rules["type"]


# ==============================================================================
# Integration Tests: FastAPI Endpoints
# ==============================================================================

def test_api_audit_endpoint_success():
    payload = {
        "name": "ErgoMax Pro Ergonomic Mesh Office Chair",
        "description": "High performance breathable ergonomic desk chair with lumbar support and 4D armrests.",
        "brand": "ErgoMax",
        "sku": "EM-01",
        "gtin": "036000291452",
        "price": 299.99,
        "price_currency": "USD",
        "availability": "https://schema.org/InStock",
        "item_condition": "https://schema.org/NewCondition",
        "image_urls": ["https://example.com/chair.jpg"],
    }
    response = client.post("/api/v1/ecommerce/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "composite_score" in data
    assert "readiness_tier" in data
    assert data["gtin_validation"]["is_valid"] is True


def test_api_audit_endpoint_exception_handling():
    payload = {
        "name": "Test Chair",
        "description": "Test description.",
        "price": 100.0,
    }
    with patch.object(EnterpriseEcommerceProductEngine, "audit_product_seo", side_effect=RuntimeError("Simulated engine fault")):
        response = client.post("/api/v1/ecommerce/audit", json=payload)
        assert response.status_code == 400
        assert "Simulated engine fault" in response.json()["detail"]


def test_api_generate_schema_endpoint_success():
    payload = {
        "product_data": {
            "name": "ErgoMax Pro Ergonomic Chair",
            "description": "Premium office desk chair designed for maximum posture support and productivity.",
            "brand": "ErgoMax",
            "price": 349.99,
            "price_currency": "USD",
        },
        "include_script_tag": True,
    }
    response = client.post("/api/v1/ecommerce/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["schema_type"] == "Product"
    assert "<script" in data["formatted_snippet"]


def test_api_generate_schema_endpoint_exception_handling():
    payload = {
        "product_data": {
            "name": "Test Product",
            "description": "Sample description.",
            "price": 50.0,
        },
        "include_script_tag": True,
    }
    with patch.object(EnterpriseEcommerceProductEngine, "generate_product_schema", side_effect=RuntimeError("Schema generation failure")):
        response = client.post("/api/v1/ecommerce/generate-schema", json=payload)
        assert response.status_code == 400
        assert "Schema generation failure" in response.json()["detail"]


def test_api_standards_endpoint_success():
    response = client.get("/api/v1/ecommerce/standards")
    assert response.status_code == 200
    data = response.json()
    assert "rich_results_spec" in data
    assert "gtin_standards" in data


def test_api_standards_endpoint_exception_handling():
    with patch.object(EnterpriseEcommerceProductEngine, "get_standards_catalog", side_effect=RuntimeError("Standards retrieval failed")):
        response = client.get("/api/v1/ecommerce/standards")
        assert response.status_code == 400
        assert "Standards retrieval failed" in response.json()["detail"]
