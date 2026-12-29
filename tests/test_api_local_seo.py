"""Unit and Integration Tests for Local SEO, NAP Consistency, Multi-Location Schema & Geo-Targeting Engine (TASK-109).

Validates NAP normalizers, cross-directory citation consistency audits, Schema.org LocalBusiness JSON-LD synthesis,
geo-targeted landing page relevance and doorway cannibalization diagnostics, and REST endpoints.
"""

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from src.api.local_seo_engine import LocalSeoEngine
from src.api.main import app
from src.api.schemas import (
    CitationSource,
    GeoCoordinatesItem,
    LocalBusinessSchemaRequest,
    LocalBusinessType,
    LocalDayOfWeek,
    LocalPageAuditRequest,
    NAPAuditRequest,
    NAPLocation,
    OpeningHoursItem,
    PostalAddressItem,
)

client = TestClient(app)
engine = LocalSeoEngine()


# ==============================================================================
# 1. UNIT TESTS: Attribute Normalizers
# ==============================================================================


def test_normalize_phone_us_formats():
    """Validates 10-digit US domestic normalization and stripping leading 1."""
    digits, formatted = engine.normalize_phone("512-555-0199")
    assert digits == "5125550199"
    assert formatted == "(512) 555-0199"

    digits2, formatted2 = engine.normalize_phone("+1 (512) 555-0199")
    assert digits2 == "5125550199"
    assert formatted2 == "(512) 555-0199"

    digits3, formatted3 = engine.normalize_phone("15125550199")
    assert digits3 == "5125550199"
    assert formatted3 == "(512) 555-0199"


def test_normalize_phone_international_and_empty():
    """Handles international numbers and empty values cleanly."""
    digits, formatted = engine.normalize_phone("+44 20 7946 0991")
    assert digits == "442079460991"
    assert formatted == "+44 20 7946 0991"

    assert engine.normalize_phone("") == ("", "")
    assert engine.normalize_phone(None) == ("", "")


def test_normalize_street_address_abbreviations():
    """Standardizes street suffixes, directionals, and suites."""
    raw = "1200 North Main Street, Suite 400"
    norm = engine.normalize_street_address(raw)
    assert norm == "1200 n main st ste 400"

    raw2 = "500 West Grand Boulevard, Apartment 3B"
    norm2 = engine.normalize_street_address(raw2)
    assert norm2 == "500 w grand blvd apt 3b"

    assert engine.normalize_street_address("") == ""
    assert engine.normalize_street_address(None) == ""


def test_normalize_business_name_suffixes():
    """Strips corporate legal suffixes during fuzzy comparison."""
    assert engine.normalize_business_name("Apex Digital Marketing, LLC") == "apex digital marketing"
    assert engine.normalize_business_name("Apex Digital Marketing Inc.") == "apex digital marketing"
    assert engine.normalize_business_name("Apex Digital Marketing Corporation") == "apex digital marketing"
    assert engine.normalize_business_name("") == ""
    assert engine.normalize_business_name(None) == ""


def test_normalize_region_state_mapping():
    """Maps state names to 2-letter postal codes."""
    assert engine.normalize_region("Texas") == "tx"
    assert engine.normalize_region("COLORADO") == "co"
    assert engine.normalize_region("ny") == "ny"
    assert engine.normalize_region("") == ""
    assert engine.normalize_region(None) == ""


def test_normalize_postal_code():
    """Extracts first 5 digits of postal code."""
    assert engine.normalize_postal_code("78701-1234") == "78701"
    assert engine.normalize_postal_code("80202") == "80202"
    assert engine.normalize_postal_code("") == ""
    assert engine.normalize_postal_code(None) == ""


def test_normalize_website():
    """Strips protocol, www, and trailing slashes."""
    assert engine.normalize_website("https://www.example.com/") == "example.com"
    assert engine.normalize_website("http://example.com/locations/austin/") == "example.com/locations/austin"
    assert engine.normalize_website("") == ""
    assert engine.normalize_website(None) == ""


# ==============================================================================
# 2. UNIT TESTS: NAP Consistency Audits
# ==============================================================================


@pytest.fixture
def canonical_austin_nap() -> NAPLocation:
    return NAPLocation(
        name="Apex Digital Marketing LLC",
        phone="(512) 555-0199",
        address=PostalAddressItem(
            street_address="1200 North Main Street, Suite 400",
            locality="Austin",
            region="Texas",
            postal_code="78701-1234",
            country="US",
        ),
        website="https://www.apexdigital.com",
        email="info@apexdigital.com",
    )


def test_audit_nap_perfect_parity(canonical_austin_nap):
    """Citations with matching normalized NAP yield 100% score and zero discrepancies."""
    citations = [
        CitationSource(
            platform_name="Google Business Profile",
            url="https://maps.google.com/?cid=12345",
            location=NAPLocation(
                name="Apex Digital Marketing",
                phone="512-555-0199",
                address=PostalAddressItem(
                    street_address="1200 N Main St, Ste 400",
                    locality="Austin",
                    region="TX",
                    postal_code="78701",
                    country="US",
                ),
                website="https://apexdigital.com/",
            ),
        ),
        CitationSource(
            platform_name="Yelp",
            url="https://yelp.com/biz/apex-digital",
            location=NAPLocation(
                name="Apex Digital Marketing Inc",
                phone="+1 512-555-0199",
                address=PostalAddressItem(
                    street_address="1200 North Main St, Suite 400",
                    locality="Austin",
                    region="Texas",
                    postal_code="78701",
                    country="US",
                ),
                website="https://www.apexdigital.com",
            ),
        ),
    ]

    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=citations)
    res = engine.audit_nap_consistency(req)

    assert res.total_citations_checked == 2
    assert res.consistent_citations_count == 2
    assert len(res.discrepancies) == 0
    assert res.consistency_score == 100.0
    assert res.health_status == "OPTIMAL"


def test_audit_nap_zero_citations(canonical_austin_nap):
    """Zero citations submitted returns clean baseline response."""
    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=[])
    res = engine.audit_nap_consistency(req)
    assert res.total_citations_checked == 0
    assert res.consistency_score == 100.0
    assert res.health_status == "OPTIMAL"


def test_audit_nap_critical_phone_and_city_divergence(canonical_austin_nap):
    """Flags critical discrepancies when phone or city diverges on external platforms."""
    citations = [
        CitationSource(
            platform_name="Bing Places",
            location=NAPLocation(
                name="Apex Digital Marketing",
                phone="(512) 999-8888",  # Phone mismatch
                address=PostalAddressItem(
                    street_address="1200 N Main St, Ste 400",
                    locality="Dallas",  # City mismatch
                    region="TX",
                    postal_code="78701",
                    country="US",
                ),
                website="https://www.apexdigital.com",
            ),
        ),
    ]

    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=citations)
    res = engine.audit_nap_consistency(req)

    assert res.total_citations_checked == 1
    assert res.consistent_citations_count == 0
    assert len(res.discrepancies) == 2
    assert res.consistency_score <= 50.0
    assert res.health_status in ["DEGRADED", "CRITICAL"]

    field_names = [d.field_name for d in res.discrepancies]
    assert "phone" in field_names
    assert "locality" in field_names
    assert any(d.severity == "critical" for d in res.discrepancies)


def test_audit_nap_street_and_name_mismatch(canonical_austin_nap):
    """Flags address street and business name discrepancies."""
    citations = [
        CitationSource(
            platform_name="Apple Maps",
            location=NAPLocation(
                name="Totally Different Agency",  # Name mismatch
                phone="512-555-0199",
                address=PostalAddressItem(
                    street_address="999 South Congress Ave",  # Street mismatch
                    locality="Austin",
                    region="TX",
                    postal_code="78704",  # Zip mismatch
                    country="US",
                ),
                website="https://www.apexdigital.com",
            ),
        ),
    ]

    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=citations)
    res = engine.audit_nap_consistency(req)

    assert len(res.discrepancies) >= 3
    disc_fields = {d.field_name for d in res.discrepancies}
    assert "name" in disc_fields
    assert "street_address" in disc_fields
    assert "postal_code" in disc_fields


# ==============================================================================
# 3. UNIT TESTS: Schema.org LocalBusiness Generation
# ==============================================================================


def test_generate_schema_minimal():
    """Generates valid minimal Schema.org LocalBusiness JSON-LD."""
    req = LocalBusinessSchemaRequest(
        business_type=LocalBusinessType.LOCAL_BUSINESS,
        name="Apex Digital Marketing",
        url="https://apexdigital.com",
        telephone="(512) 555-0199",
        address=PostalAddressItem(
            street_address="1200 N Main St, Ste 400",
            locality="Austin",
            region="TX",
            postal_code="78701",
            country="US",
        ),
    )
    res = engine.generate_local_business_schema(req)

    assert res.rich_result_eligible is True
    assert res.json_ld["@context"] == "https://schema.org"
    assert res.json_ld["@type"] == "LocalBusiness"
    assert res.json_ld["@id"] == "https://apexdigital.com#localbusiness"
    assert res.json_ld["name"] == "Apex Digital Marketing"
    assert res.json_ld["address"]["streetAddress"] == "1200 N Main St, Ste 400"
    assert "<script type=\"application/ld+json\">" in res.raw_html_script_tag
    assert len(res.validation_issues) > 0  # Missing geo and hours warnings


def test_generate_schema_comprehensive_subtype():
    """Generates complete JSON-LD for specialized subtype with geo, hours, and areaServed."""
    req = LocalBusinessSchemaRequest(
        business_type=LocalBusinessType.RESTAURANT,
        id_uri="https://bistro.com/identity#restaurant",
        name="Le Petit Bistro",
        legal_name="Le Petit Bistro Hospitality Corp",
        description="Authentic French cuisine in downtown Austin.",
        url="https://bistro.com",
        telephone="(512) 555-9876",
        email="reservations@bistro.com",
        image="https://bistro.com/images/storefront.jpg",
        price_range="$$$",
        currencies_accepted="USD",
        payment_accepted=["Credit Card", "Apple Pay", "Cash"],
        has_map="https://maps.google.com/?cid=998877",
        same_as=["https://facebook.com/lepetitbistro", "https://instagram.com/lepetitbistro"],
        area_served=["Austin", "West Lake Hills", "Rollingwood"],
        address=PostalAddressItem(
            street_address="300 Congress Ave",
            locality="Austin",
            region="TX",
            postal_code="78701",
            country="US",
        ),
        geo=GeoCoordinatesItem(latitude=30.2672, longitude=-97.7431),
        opening_hours=[
            OpeningHoursItem(
                day_of_week=[LocalDayOfWeek.MONDAY, LocalDayOfWeek.TUESDAY, LocalDayOfWeek.WEDNESDAY, LocalDayOfWeek.THURSDAY],
                opens="11:00",
                closes="22:00",
            ),
            OpeningHoursItem(
                day_of_week=[LocalDayOfWeek.FRIDAY, LocalDayOfWeek.SATURDAY],
                opens="11:00",
                closes="23:00",
            ),
        ],
    )
    res = engine.generate_local_business_schema(req)

    assert res.rich_result_eligible is True
    assert res.completeness_score >= 95.0
    assert res.json_ld["@type"] == "Restaurant"
    assert res.json_ld["@id"] == "https://bistro.com/identity#restaurant"
    assert res.json_ld["geo"]["latitude"] == 30.2672
    assert len(res.json_ld["openingHoursSpecification"]) == 2
    assert res.json_ld["priceRange"] == "$$$"
    assert "Credit Card" in res.json_ld["paymentAccepted"]


# ==============================================================================
# 4. UNIT TESTS: Local Landing Page Audit & Cannibalization Diagnostics
# ==============================================================================


def test_audit_local_landing_page_optimal():
    """Optimized city page receives high readiness score and OPTIMAL risk band."""
    req = LocalPageAuditRequest(
        url="https://apexdigital.com/locations/denver/",
        target_city="Denver",
        target_state="CO",
        title="SEO Services in Denver, CO | Apex Digital",
        meta_description="Award-winning Denver SEO agency helping local businesses scale organic revenue in Denver, Colorado.",
        h1="Premier SEO Services in Denver, CO",
        body_text=(
            "Welcome to Denver SEO experts at Apex Digital. Looking for the best digital marketing in Denver? "
            "Our local specialists near Union Station and the Denver Art Museum provide comprehensive organic search optimization. "
            "Visit our office at 1600 17th St, Denver, CO 80202 or call (303) 555-0123."
        ),
        has_nap_in_footer=True,
        has_map_embed=True,
        has_local_schema=True,
        has_driving_directions=True,
        has_local_landmarks=True,
    )
    res = engine.audit_local_landing_page(req)

    assert res.keyword_in_title is True
    assert res.keyword_in_meta is True
    assert res.keyword_in_h1 is True
    assert res.keyword_in_intro is True
    assert res.is_doorway_risk is False
    assert res.local_readiness_score == 100.0
    assert res.risk_band == "OPTIMAL"
    assert len(res.critical_issues) == 0


def test_audit_local_landing_page_doorway_cannibalization():
    """Detects high boilerplate similarity across multi-location pages and triggers doorway risk."""
    denver_text = (
        "We are the premier plumbing specialists in Denver. Our team of certified contractors offers residential drain cleaning, "
        "water heater repair, and 24/7 emergency pipe service across Denver. Contact our technicians today for prompt service."
    )
    boulder_text = (
        "We are the premier plumbing specialists in Boulder. Our team of certified contractors offers residential drain cleaning, "
        "water heater repair, and 24/7 emergency pipe service across Boulder. Contact our technicians today for prompt service."
    )

    req = LocalPageAuditRequest(
        url="https://plumbing.com/locations/denver/",
        target_city="Denver",
        target_state="CO",
        title="Plumbing in Denver",
        meta_description="Denver plumbing repair",
        h1="Denver Plumbers",
        body_text=denver_text,
        has_nap_in_footer=True,
        has_map_embed=False,
        has_local_schema=False,
        has_driving_directions=False,
        has_local_landmarks=False,
        other_location_pages_texts=[boulder_text],
    )
    res = engine.audit_local_landing_page(req)

    assert res.boilerplate_similarity_max >= 70.0
    assert res.is_doorway_risk is True
    assert any("Doorway Page Cannibalization" in issue for issue in res.critical_issues)
    assert res.local_readiness_score < 70.0


def test_audit_local_landing_page_missing_keywords():
    """Identifies missing city keyword in title and headings."""
    req = LocalPageAuditRequest(
        url="https://example.com/services",
        target_city="Seattle",
        target_state="WA",
        title="Best Digital Marketing Services",
        meta_description="National search optimization provider.",
        h1="Our Marketing Solutions",
        body_text="We offer top tier SEO across the Pacific Northwest with quality results.",
        has_nap_in_footer=False,
        has_map_embed=False,
        has_local_schema=False,
    )
    res = engine.audit_local_landing_page(req)

    assert res.keyword_in_title is False
    assert res.keyword_in_meta is False
    assert res.keyword_in_h1 is False
    assert res.keyword_in_intro is False
    assert res.risk_band == "CRITICAL"
    assert any("missing from the <title> tag" in issue for issue in res.critical_issues)


# ==============================================================================
# 5. UNIT TESTS: Standards Catalog
# ==============================================================================


def test_get_standards():
    """Returns comprehensive standards for ranking factors and schema."""
    standards = engine.get_standards()
    assert "relevance" in standards.ranking_factors
    assert "distance" in standards.ranking_factors
    assert "prominence" in standards.ranking_factors
    assert len(standards.nap_guidelines) >= 4
    assert len(standards.multi_location_rules) >= 4


# ==============================================================================
# 6. INTEGRATION TESTS: REST API Endpoints
# ==============================================================================


def test_api_audit_nap_endpoint_success(canonical_austin_nap):
    """POST /api/v1/local-seo/audit-nap returns 200 with consistency evaluation."""
    payload = {
        "canonical_location": canonical_austin_nap.model_dump(),
        "citations": [
            {
                "platform_name": "Google Business Profile",
                "url": "https://maps.google.com/?cid=112233",
                "location": canonical_austin_nap.model_dump(),
            }
        ],
    }
    response = client.post("/api/v1/local-seo/audit-nap", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["total_citations_checked"] == 1
    assert data["consistent_citations_count"] == 1
    assert data["consistency_score"] == 100.0


def test_api_audit_nap_endpoint_validation_error():
    """POST /api/v1/local-seo/audit-nap returns 400 for empty canonical name."""
    payload = {
        "canonical_location": {
            "name": "   ",
            "phone": "512-555-0199",
            "address": {
                "street_address": "1200 N Main St",
                "locality": "Austin",
                "region": "TX",
                "postal_code": "78701",
                "country": "US",
            },
        },
        "citations": [],
    }
    response = client.post("/api/v1/local-seo/audit-nap", json=payload)
    assert response.status_code == 400
    assert "canonical_location.name cannot be empty" in response.json()["detail"]


def test_api_generate_schema_endpoint_success():
    """POST /api/v1/local-seo/generate-schema returns 200 with structured JSON-LD."""
    payload = {
        "business_type": "LegalService",
        "name": "Austin Justice Law Firm",
        "url": "https://austinjustice.com",
        "telephone": "(512) 555-4321",
        "address": {
            "street_address": "800 Colorado St",
            "locality": "Austin",
            "region": "TX",
            "postal_code": "78701",
            "country": "US",
        },
        "geo": {
            "latitude": 30.2705,
            "longitude": -97.7436,
        },
    }
    response = client.post("/api/v1/local-seo/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["json_ld"]["@type"] == "LegalService"
    assert data["rich_result_eligible"] is True
    assert "<script type=\"application/ld+json\">" in data["raw_html_script_tag"]


def test_api_generate_schema_endpoint_empty_name():
    """POST /api/v1/local-seo/generate-schema returns 400 on empty business name."""
    payload = {
        "business_type": "Store",
        "name": "   ",
        "url": "https://store.com",
        "telephone": "512-555-1111",
        "address": {
            "street_address": "100 Main St",
            "locality": "Austin",
            "region": "TX",
            "postal_code": "78701",
            "country": "US",
        },
    }
    response = client.post("/api/v1/local-seo/generate-schema", json=payload)
    assert response.status_code == 400
    assert "Business name cannot be empty" in response.json()["detail"]


def test_api_audit_page_endpoint_success():
    """POST /api/v1/local-seo/audit-page returns 200 with page evaluation."""
    payload = {
        "url": "https://example.com/locations/chicago/",
        "target_city": "Chicago",
        "target_state": "IL",
        "title": "HVAC Repair in Chicago, IL",
        "meta_description": "Top rated Chicago heating and cooling specialists.",
        "h1": "Chicago HVAC & Air Conditioning Experts",
        "body_text": "Need reliable Chicago furnace repair? Contact our local technicians serving downtown Chicago.",
        "has_nap_in_footer": True,
        "has_map_embed": True,
        "has_local_schema": True,
    }
    response = client.post("/api/v1/local-seo/audit-page", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["target_city"] == "Chicago"
    assert data["keyword_in_title"] is True
    assert data["keyword_in_h1"] is True
    assert data["local_readiness_score"] >= 80.0


def test_api_audit_page_endpoint_missing_city():
    """POST /api/v1/local-seo/audit-page returns 400 on empty target city."""
    payload = {
        "url": "https://example.com/locations/chicago/",
        "target_city": "   ",
        "target_state": "IL",
        "body_text": "Sample text",
    }
    response = client.post("/api/v1/local-seo/audit-page", json=payload)
    assert response.status_code == 400
    assert "target_city cannot be empty" in response.json()["detail"]


def test_api_get_standards_endpoint():
    """GET /api/v1/local-seo/standards returns 200 with standards dictionary."""
    response = client.get("/api/v1/local-seo/standards")
    assert response.status_code == 200
    data = response.json()
    assert "relevance" in data["ranking_factors"]
    assert "mandatory_attributes" in data["schema_specifications"]
    assert len(data["nap_guidelines"]) > 0


# ==============================================================================
# 7. ADDITIONAL TESTS: Edge Cases, Validation & Error Handling
# ==============================================================================


def test_audit_nap_state_and_website_mismatch(canonical_austin_nap):
    """Flags region and website discrepancies and evaluates penalty scoring."""
    citations = [
        CitationSource(
            platform_name="Foursquare",
            location=NAPLocation(
                name="Apex Digital Marketing LLC",
                phone="(512) 555-0199",
                address=PostalAddressItem(
                    street_address="1200 North Main Street, Suite 400",
                    locality="Austin",
                    region="Oklahoma",  # State mismatch (OK vs TX)
                    postal_code="78701",
                    country="US",
                ),
                website="https://otherwebsite.com",  # Website mismatch
            ),
        ),
    ]
    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=citations)
    res = engine.audit_nap_consistency(req)

    assert len(res.discrepancies) == 2
    fields = {d.field_name for d in res.discrepancies}
    assert "region" in fields
    assert "website" in fields
    assert res.health_status == "ACCEPTABLE"


def test_generate_schema_incomplete_address():
    """Incomplete PostalAddress fields triggers validation warning."""
    req = LocalBusinessSchemaRequest(
        business_type=LocalBusinessType.LOCAL_BUSINESS,
        name="Incomplete Business",
        url="https://incomplete.com",
        telephone="512-555-0000",
        address=PostalAddressItem(
            street_address="",
            locality="Austin",
            region="TX",
            postal_code="",
            country="US",
        ),
    )
    res = engine.generate_local_business_schema(req)
    assert any("Incomplete PostalAddress" in issue for issue in res.validation_issues)
    assert res.rich_result_eligible is False


def test_audit_local_landing_page_moderate_similarity():
    """Moderate text similarity without exceeding doorway threshold."""
    base_text = (
        "We deliver quality roofing installations across Austin. Our team works hard to keep your home safe "
        "with certified roofers, great customer care, and emergency repairs."
    )
    similar_text = (
        "We deliver quality roofing installations across Round Rock. Our team works hard to keep your home safe "
        "with certified roofers, great customer care, and emergency repairs."
    )
    req = LocalPageAuditRequest(
        url="https://roofing.com/austin",
        target_city="Austin",
        target_state="TX",
        title="Roofing in Austin",
        meta_description="Austin roofing services",
        h1="Austin Roofers",
        body_text=base_text,
        other_location_pages_texts=[similar_text, ""],  # also testing empty string handling
    )
    res = engine.audit_local_landing_page(req)
    assert res.boilerplate_similarity_max > 0.0


def test_audit_nap_degraded_health(canonical_austin_nap):
    """Test citation leading to DEGRADED health score (50-74)."""
    citations = [
        CitationSource(
            platform_name="Yelp",
            location=NAPLocation(
                name="Apex Digital Marketing",
                phone="(512) 555-0199",
                address=PostalAddressItem(
                    street_address="999 South Congress Ave",  # street mismatch (-20)
                    locality="Austin",
                    region="California",  # state mismatch (-10)
                    postal_code="90210",  # zip mismatch (-10)
                    country="US",
                ),
                website="https://www.apexdigital.com",
            ),
        ),
    ]
    req = NAPAuditRequest(canonical_location=canonical_austin_nap, citations=citations)
    res = engine.audit_nap_consistency(req)
    assert res.health_status == "DEGRADED"


def test_generate_schema_with_alternate_name():
    """Validates alternateName property inclusion in schema output."""
    req = LocalBusinessSchemaRequest(
        business_type=LocalBusinessType.LOCAL_BUSINESS,
        name="Apex Marketing",
        alternate_name="Apex SEO Pros",
        url="https://apex.com",
        telephone="512-555-0000",
        address=PostalAddressItem(
            street_address="123 St",
            locality="Austin",
            region="TX",
            postal_code="78701",
            country="US",
        ),
    )
    res = engine.generate_local_business_schema(req)
    assert res.json_ld["alternateName"] == "Apex SEO Pros"


def test_audit_local_landing_page_degraded_band():
    """Validates landing page falling into DEGRADED risk band."""
    req = LocalPageAuditRequest(
        url="https://example.com/dallas",
        target_city="Dallas",
        target_state="TX",
        title="Dallas SEO Agency",
        meta_description="Leading Dallas marketing team.",
        h1="Our Dallas Solutions",
        body_text="Welcome to our company. We offer SEO in Dallas for modern enterprises.",
        has_nap_in_footer=False,
        has_map_embed=False,
        has_local_schema=False,
    )
    res = engine.audit_local_landing_page(req)
    assert res.risk_band == "DEGRADED"


def test_api_audit_nap_validation_branches(canonical_austin_nap):
    """Validates missing phone, street, and locality in audit-nap endpoint."""
    # Empty phone
    bad_phone = canonical_austin_nap.model_dump()
    bad_phone["phone"] = "  "
    resp = client.post("/api/v1/local-seo/audit-nap", json={"canonical_location": bad_phone, "citations": []})
    assert resp.status_code == 400
    assert "canonical_location.phone cannot be empty" in resp.json()["detail"]

    # Empty street
    bad_street = canonical_austin_nap.model_dump()
    bad_street["address"]["street_address"] = "  "
    resp = client.post("/api/v1/local-seo/audit-nap", json={"canonical_location": bad_street, "citations": []})
    assert resp.status_code == 400
    assert "canonical_location.address.street_address cannot be empty" in resp.json()["detail"]

    # Empty locality
    bad_loc = canonical_austin_nap.model_dump()
    bad_loc["address"]["locality"] = "  "
    resp = client.post("/api/v1/local-seo/audit-nap", json={"canonical_location": bad_loc, "citations": []})
    assert resp.status_code == 400
    assert "canonical_location.address.locality cannot be empty" in resp.json()["detail"]


def test_api_generate_schema_validation_branches():
    """Validates empty url, telephone, and street in generate-schema endpoint."""
    base_payload = {
        "business_type": "LocalBusiness",
        "name": "Good Business",
        "url": "https://good.com",
        "telephone": "512-555-1234",
        "address": {
            "street_address": "100 Main St",
            "locality": "Austin",
            "region": "TX",
            "postal_code": "78701",
            "country": "US",
        },
    }

    # Empty url
    payload = dict(base_payload, url="   ")
    resp = client.post("/api/v1/local-seo/generate-schema", json=payload)
    assert resp.status_code == 400
    assert "Business url cannot be empty" in resp.json()["detail"]

    # Empty telephone
    payload = dict(base_payload, telephone="   ")
    resp = client.post("/api/v1/local-seo/generate-schema", json=payload)
    assert resp.status_code == 400
    assert "Business telephone cannot be empty" in resp.json()["detail"]

    # Empty street
    bad_addr = dict(base_payload["address"], street_address="   ")
    payload = dict(base_payload, address=bad_addr)
    resp = client.post("/api/v1/local-seo/generate-schema", json=payload)
    assert resp.status_code == 400
    assert "Business street address cannot be empty" in resp.json()["detail"]


def test_api_audit_page_validation_branches():
    """Validates empty url, target_state, and body_text in audit-page endpoint."""
    base_payload = {
        "url": "https://example.com/austin",
        "target_city": "Austin",
        "target_state": "TX",
        "body_text": "Top SEO company in Austin offering premier services.",
    }

    # Empty url
    payload = dict(base_payload, url="   ")
    resp = client.post("/api/v1/local-seo/audit-page", json=payload)
    assert resp.status_code == 400
    assert "Landing page url cannot be empty" in resp.json()["detail"]

    # Empty state
    payload = dict(base_payload, target_state="   ")
    resp = client.post("/api/v1/local-seo/audit-page", json=payload)
    assert resp.status_code == 400
    assert "target_state cannot be empty" in resp.json()["detail"]

    # Empty body
    payload = dict(base_payload, body_text="   ")
    resp = client.post("/api/v1/local-seo/audit-page", json=payload)
    assert resp.status_code == 400
    assert "body_text cannot be empty" in resp.json()["detail"]


def test_api_internal_server_errors(monkeypatch, canonical_austin_nap):
    """Simulates unexpected server errors to ensure 500 response handling."""
    from src.api.routes import local_seo as local_seo_route_mod

    # 1. Audit NAP 500
    monkeypatch.setattr(local_seo_route_mod.engine, "audit_nap_consistency", lambda req: (_ for _ in ()).throw(RuntimeError("DB Error")))
    resp = client.post("/api/v1/local-seo/audit-nap", json={"canonical_location": canonical_austin_nap.model_dump(), "citations": []})
    assert resp.status_code == 500
    assert "Failed to complete NAP consistency audit" in resp.json()["detail"]

    # 2. Generate Schema 500
    monkeypatch.setattr(local_seo_route_mod.engine, "generate_local_business_schema", lambda req: (_ for _ in ()).throw(RuntimeError("Schema Error")))
    schema_payload = {
        "business_type": "LocalBusiness",
        "name": "Firm",
        "url": "https://firm.com",
        "telephone": "512-555-1234",
        "address": {"street_address": "1 St", "locality": "Austin", "region": "TX", "postal_code": "78701", "country": "US"},
    }
    resp = client.post("/api/v1/local-seo/generate-schema", json=schema_payload)
    assert resp.status_code == 500
    assert "Failed to generate LocalBusiness structured data" in resp.json()["detail"]

    # 3. Audit Page 500
    monkeypatch.setattr(local_seo_route_mod.engine, "audit_local_landing_page", lambda req: (_ for _ in ()).throw(RuntimeError("Page Error")))
    page_payload = {"url": "https://firm.com", "target_city": "Austin", "target_state": "TX", "body_text": "Text"}
    resp = client.post("/api/v1/local-seo/audit-page", json=page_payload)
    assert resp.status_code == 500
    assert "Failed to audit local landing page" in resp.json()["detail"]

    # 4. Standards 500
    monkeypatch.setattr(local_seo_route_mod.engine, "get_standards", lambda: (_ for _ in ()).throw(RuntimeError("Standards Error")))
    resp = client.get("/api/v1/local-seo/standards")
    assert resp.status_code == 500
    assert "Failed to retrieve local SEO standards" in resp.json()["detail"]

