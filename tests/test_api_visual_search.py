"""
Comprehensive Unit & Integration Test Suite for Enterprise Visual Search,
Google Lens & Image Entity Optimization Platform (TASK-119).

Ensures 100% statement coverage across:
- src/visual_search.py
- src/api/routes/visual_search.py
"""

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.visual_search import (
    EnterpriseVisualSearchEngine,
)
from src.api.routes.visual_search import router as visual_search_router
from src.api.schemas import (
    ContextAlignmentRequest,
    ContextAlignmentResponse,
    ImageSchemaGenRequest,
    ImageSchemaGenResponse,
    MultiSearchQuery,
    MultiSearchVariationsRequest,
    MultiSearchVariationsResponse,
    VisualEntity,
    VisualEntityCategory,
    VisualReadinessScore,
    VisualReadinessTier,
    VisualSearchAuditRequest,
    VisualSearchAuditResponse,
    VisualSearchStandardsResponse,
)

app = FastAPI()
app.include_router(visual_search_router)
client = TestClient(app)


# ==============================================================================
# Engine Unit Tests: Resolution, Aspect Ratio & Discover Eligibility
# ==============================================================================

def test_resolution_audit_invalid_dimensions():
    engine = EnterpriseVisualSearchEngine()
    res = engine.audit_resolution_and_aspect_ratio(width=0, height=800)
    assert res["score"] == 0.0
    assert res["discover_eligible"] is False
    assert res["lens_clarity_tier"] == "CRITICAL"
    assert "Invalid image dimensions" in res["warnings"][0]

    res_neg = engine.audit_resolution_and_aspect_ratio(width=1200, height=-10)
    assert res_neg["score"] == 0.0
    assert res_neg["aspect_ratio_str"] == "invalid"


def test_resolution_audit_aspect_ratio_branches():
    engine = EnterpriseVisualSearchEngine()

    # 16:9 ratio (1.777)
    res_16_9 = engine.audit_resolution_and_aspect_ratio(width=1920, height=1080, has_max_preview_large=True)
    assert res_16_9["aspect_ratio_str"] == "16:9"
    assert res_16_9["discover_eligible"] is True
    assert res_16_9["lens_clarity_tier"] == "OPTIMAL"

    # 4:3 ratio (1.333)
    res_4_3 = engine.audit_resolution_and_aspect_ratio(width=1600, height=1200, has_max_preview_large=True)
    assert res_4_3["aspect_ratio_str"] == "4:3"
    assert res_4_3["discover_eligible"] is True

    # 1:1 ratio (1.0)
    res_1_1 = engine.audit_resolution_and_aspect_ratio(width=1200, height=1200, has_max_preview_large=True)
    assert res_1_1["aspect_ratio_str"] == "1:1"
    assert res_1_1["discover_eligible"] is True

    # 3:4 ratio (0.75)
    res_3_4 = engine.audit_resolution_and_aspect_ratio(width=600, height=800, has_max_preview_large=False)
    assert res_3_4["aspect_ratio_str"] == "3:4"
    assert res_3_4["discover_eligible"] is False
    assert res_3_4["lens_clarity_tier"] == "DEGRADED"
    assert any("max-image-preview:large" in w for w in res_3_4["warnings"])

    # 9:16 ratio (0.562)
    res_9_16 = engine.audit_resolution_and_aspect_ratio(width=900, height=1600, has_max_preview_large=True)
    assert res_9_16["aspect_ratio_str"] == "9:16"
    assert res_9_16["discover_eligible"] is False

    # Arbitrary ratio (e.g. banner 3.125:1)
    res_custom = engine.audit_resolution_and_aspect_ratio(width=2500, height=800, has_max_preview_large=True)
    assert ":1" in res_custom["aspect_ratio_str"]
    assert res_custom["discover_eligible"] is False
    assert any("Extreme aspect ratio" in w for w in res_custom["warnings"])


def test_resolution_audit_width_tiers():
    engine = EnterpriseVisualSearchEngine()

    # ACCEPTABLE (800px)
    res_800 = engine.audit_resolution_and_aspect_ratio(width=850, height=850, has_max_preview_large=True)
    assert res_800["lens_clarity_tier"] == "ACCEPTABLE"
    assert res_800["discover_eligible"] is False

    # DEGRADED (400px - 799px)
    res_500 = engine.audit_resolution_and_aspect_ratio(width=500, height=500, has_max_preview_large=True)
    assert res_500["lens_clarity_tier"] == "DEGRADED"

    # CRITICAL (< 400px)
    res_250 = engine.audit_resolution_and_aspect_ratio(width=250, height=250, has_max_preview_large=True)
    assert res_250["lens_clarity_tier"] == "CRITICAL"
    assert any("too low for reliable Google Lens" in w for w in res_250["warnings"])


# ==============================================================================
# Engine Unit Tests: Tokenization & Semantic Co-occurrence
# ==============================================================================

def test_tokenize_text_branches():
    engine = EnterpriseVisualSearchEngine()

    # Empty text
    assert engine._tokenize_text("") == []
    assert engine._tokenize_text(None) == []

    # Text with stopwords, punctuation, hyphens, and short tokens
    tokens = engine._tokenize_text("The Modern Ergonomic-Chair is a photo with a-b-c 123!")
    assert "modern" in tokens
    assert "ergonomic" in tokens
    assert "chair" in tokens
    assert "the" not in tokens
    assert "photo" not in tokens
    assert "is" not in tokens


def test_semantic_co_occurrence_branches():
    engine = EnterpriseVisualSearchEngine()

    # Camera default filename + empty alt + empty caption + empty surrounding text
    res_empty = engine.audit_semantic_co_occurrence(
        filename="IMG_20260907.jpg",
        alt_text="",
        caption="",
        target_keyword="ergonomic office chair",
        heading="",
        surrounding_text="",
    )
    assert res_empty["filename_score"] == 15.0
    assert res_empty["alt_text_score"] == 0.0
    assert res_empty["caption_score"] == 40.0
    assert res_empty["surrounding_text_score"] == 45.0
    assert any("camera default" in w for w in res_empty["warnings"])
    assert any("missing or empty" in w for w in res_empty["warnings"])

    # Alt text starts with 'image of'
    res_img_of = engine.audit_semantic_co_occurrence(
        filename="ergonomic-chair.webp",
        alt_text="Image of an ergonomic chair in office",
        caption="",
        target_keyword="ergonomic chair",
        heading="Best Ergonomic Chairs",
        surrounding_text="Here is our top rated ergonomic chair review.",
    )
    assert res_img_of["alt_text_score"] == 50.0
    assert any("redundant filler prefix" in w for w in res_img_of["warnings"])

    # Alt text too brief (<20 chars)
    res_brief = engine.audit_semantic_co_occurrence(
        filename="chair.webp",
        alt_text="A chair",
        caption="",
        target_keyword="chair",
        heading="",
        surrounding_text="",
    )
    assert res_brief["alt_text_score"] == 60.0
    assert any("brief" in w for w in res_brief["warnings"])

    # Alt text too long (>150 chars)
    long_alt = "This is a very long alt text that exceeds one hundred and fifty characters easily by repeating words about ergonomic office chairs, office furniture, mesh backs, lumbar support and warranties."
    res_long = engine.audit_semantic_co_occurrence(
        filename="chair.webp",
        alt_text=long_alt,
        caption="",
        target_keyword="chair",
        heading="",
        surrounding_text="",
    )
    assert res_long["alt_text_score"] == 70.0
    assert any("unusually long" in w for w in res_long["warnings"])

    # Descriptive filename with NO overlap, alt text with NO overlap
    res_no_overlap = engine.audit_semantic_co_occurrence(
        filename="random-product-catalog.png",
        alt_text="A stylish seating arrangement for conference rooms",
        caption="Modern boardroom setup.",
        target_keyword="standing desk converter",
        heading="Standing Desk Reviews",
        surrounding_text="We tested height adjustable desks for your home setup.",
    )
    assert res_no_overlap["filename_score"] == 65.0
    assert res_no_overlap["alt_text_score"] == 75.0
    assert res_no_overlap["caption_score"] == 75.0

    # High overlap across all signals
    res_optimal = engine.audit_semantic_co_occurrence(
        filename="herman-miller-ergonomic-office-chair.webp",
        alt_text="Herman Miller Aeron ergonomic office chair with lumbar support",
        caption="The Herman Miller Aeron ergonomic chair setup in a modern workspace.",
        target_keyword="ergonomic office chair",
        heading="Ergonomic Office Chair Buying Guide",
        surrounding_text="Our review of the Herman Miller ergonomic office chair highlights back posture.",
    )
    assert res_optimal["filename_score"] >= 80.0
    assert res_optimal["alt_text_score"] >= 80.0
    assert res_optimal["caption_score"] >= 70.0
    assert res_optimal["surrounding_text_score"] >= 70.0
    assert res_optimal["co_occurrence_score"] >= 75.0


# ==============================================================================
# Engine Unit Tests: Entity Detection & Multi-Search
# ==============================================================================

def test_detect_visual_entities_known_and_fallback():
    engine = EnterpriseVisualSearchEngine()

    # Detect known entities with multiple occurrences for high confidence
    text = "Review of the Herman Miller Ergonomic Chair in black leather and modern minimalist style at Colosseum."
    entities = engine.detect_visual_entities(text_context=text, target_keyword="Herman Miller")
    names = [e.name for e in entities]
    assert "Herman Miller" in names
    assert "Ergonomic Chair" in names
    assert "Black" in names
    assert "Leather" in names
    assert "Minimalist" in names
    assert "Colosseum" in names

    # Verify entity properties
    hm_entity = next(e for e in entities if e.name == "Herman Miller")
    assert hm_entity.category == VisualEntityCategory.BRAND
    assert hm_entity.wikidata_id == "Q1610292"
    assert hm_entity.schema_type == "Brand"
    assert hm_entity.confidence >= 0.70

    # Fallback to target keyword when no curated entities match
    fallback_entities = engine.detect_visual_entities(text_context="Completely unrelated jargon", target_keyword="Quantum Widget")
    assert len(fallback_entities) == 1
    assert fallback_entities[0].name == "Quantum Widget"
    assert fallback_entities[0].category == VisualEntityCategory.OBJECT
    assert fallback_entities[0].confidence == 0.65

    # Completely empty context and target keyword
    empty_entities = engine.detect_visual_entities(text_context="", target_keyword="")
    assert len(empty_entities) == 0


def test_generate_multi_search_variations():
    engine = EnterpriseVisualSearchEngine()

    # Without custom attributes or target query
    queries = engine.generate_multi_search_variations(primary_entity="linen blazer")
    assert len(queries) >= 8
    query_texts = [q.query_text for q in queries]
    assert any("in black" in t for t in query_texts)
    assert any("in genuine leather" in t for t in query_texts)
    assert any("modern minimalist style" in t for t in query_texts)
    assert any("for small spaces" in t for t in query_texts)
    assert any("affordable alternative" in t for t in query_texts)

    # With custom attributes and target query override
    custom_attrs = {"color": "olive green", "material": "organic linen"}
    custom_queries = engine.generate_multi_search_variations(
        primary_entity="jacket",
        attributes=custom_attrs,
        target_query="linen blazer",
    )
    assert len(custom_queries) >= 10
    custom_texts = [q.query_text for q in custom_queries]
    assert "linen blazer in olive green" in custom_texts
    assert "linen blazer in organic linen" in custom_texts
    assert any(q.estimated_lens_propensity == 92.0 for q in custom_queries)


# ==============================================================================
# Engine Unit Tests: SafeSearch, Licensing & Schema.org ImageObject
# ==============================================================================

def test_audit_safesearch_and_licensing_branches():
    engine = EnterpriseVisualSearchEngine()

    # Safe content with valid licensing and creator
    res_safe = engine.audit_safesearch_and_licensing(
        text_context="High quality modern architectural photography",
        license_url="https://example.com/license",
        creator_name="Jane Doe Photography",
    )
    assert res_safe["safesearch_compliant"] is True
    assert res_safe["licensable_badge_eligible"] is True
    assert res_safe["metadata_factor"] == 20.0
    assert res_safe["compliance_factor"] == 15.0

    # Unsafe content triggering term suppression
    res_unsafe = engine.audit_safesearch_and_licensing(
        text_context="This contains explicit nsfw imagery and gore photos",
        license_url=None,
        creator_name="",
    )
    assert res_unsafe["safesearch_compliant"] is False
    assert res_unsafe["licensable_badge_eligible"] is False
    assert res_unsafe["compliance_factor"] == 5.0
    assert res_unsafe["metadata_factor"] == 0.0
    assert any("SafeSearch suppression" in w for w in res_unsafe["warnings"])
    assert any("Missing image licensing URL" in w for w in res_unsafe["warnings"])
    assert any("Missing creator or photographer" in w for w in res_unsafe["warnings"])


def test_generate_image_object_schema_full_and_minimal():
    engine = EnterpriseVisualSearchEngine()

    # Full parameters with Licensable Badge
    schema_resp = engine.generate_image_object_schema(
        content_url="https://example.com/images/aeron-chair.webp",
        name="Herman Miller Aeron Chair",
        thumbnail_url="https://example.com/images/aeron-chair-thumb.webp",
        caption="Herman Miller Aeron office chair in Graphite finish",
        description="Premium ergonomic chair engineered for lumbar support",
        width=1920,
        height=1080,
        creator_name="Herman Miller Design",
        creator_type="Person",
        license_url="https://example.com/license",
        acquire_license_page="https://example.com/licensing/buy",
        representative_of_page=True,
        about_entities=["Ergonomic Chair", "Herman Miller"],
    )
    assert schema_resp.has_licensing_badge_markup is True
    assert len(schema_resp.validation_warnings) == 0
    assert schema_resp.schema_json_ld["@type"] == "ImageObject"
    assert schema_resp.schema_json_ld["width"] == "1920 px"
    assert schema_resp.schema_json_ld["height"] == "1080 px"
    assert schema_resp.schema_json_ld["license"] == "https://example.com/license"
    assert schema_resp.schema_json_ld["acquireLicensePage"] == "https://example.com/licensing/buy"
    assert "<script type=\"application/ld+json\">" in schema_resp.schema_snippet_html
    assert len(schema_resp.schema_json_ld["about"]) == 2

    # Minimal parameters (missing dimensions, missing licensing)
    schema_minimal = engine.generate_image_object_schema(
        content_url="https://example.com/images/simple.jpg",
        name="Simple Image",
        creator_type="CustomNonStandard",  # Fallback to Organization
    )
    assert schema_minimal.has_licensing_badge_markup is False
    assert any("dimensions" in w for w in schema_minimal.validation_warnings)
    assert any("license" in w for w in schema_minimal.validation_warnings)
    assert any("acquireLicensePage" in w for w in schema_minimal.validation_warnings)


# ==============================================================================
# Engine Unit Tests: Comprehensive Audit & Context Alignment
# ==============================================================================

def test_audit_visual_search_tiers():
    engine = EnterpriseVisualSearchEngine()

    # 1. OPTIMAL Tier (>= 85.0)
    req_optimal = VisualSearchAuditRequest(
        image_url="https://example.com/images/herman-miller-aeron-ergonomic-chair.webp",
        image_width=1920,
        image_height=1080,
        image_format="WEBP",
        alt_text="Herman Miller Aeron ergonomic office chair with postured lumbar support",
        caption="The Herman Miller Aeron ergonomic chair setup in a minimalist office workspace.",
        target_keyword="ergonomic office chair",
        page_heading="Best Ergonomic Office Chairs of 2026",
        surrounding_text="Our detailed review of the Herman Miller Aeron ergonomic office chair highlights posture.",
        has_image_schema=True,
        license_url="https://example.com/license",
        creator_name="Workspace Design Lab",
        max_image_preview_large=True,
    )
    resp_optimal = engine.audit_visual_search(req_optimal)
    assert resp_optimal.readiness.tier == VisualReadinessTier.OPTIMAL
    assert resp_optimal.readiness.composite_score >= 85.0
    assert resp_optimal.discover_eligible is True
    assert resp_optimal.safesearch_compliant is True
    assert resp_optimal.licensable_badge_eligible is True

    # 2. ACCEPTABLE Tier (70.0 - 84.9)
    req_acc = VisualSearchAuditRequest(
        image_url="https://example.com/images/modern-chair.webp",
        image_width=900,
        image_height=900,
        image_format="WEBP",
        alt_text="Modern ergonomic desk chair in office",
        caption="Modern desk chair setup",
        target_keyword="ergonomic chair",
        page_heading="Ergonomic Chairs",
        surrounding_text="Desk chair review.",
        has_image_schema=False,
        license_url="https://example.com/license",
        creator_name="John Doe",
        max_image_preview_large=True,
    )
    resp_acc = engine.audit_visual_search(req_acc)
    assert resp_acc.readiness.tier == VisualReadinessTier.ACCEPTABLE
    assert 70.0 <= resp_acc.readiness.composite_score < 85.0

    # 3. DEGRADED Tier (50.0 - 69.9)
    req_deg = VisualSearchAuditRequest(
        image_url="https://example.com/images/chair.jpg",
        image_width=800,
        image_height=800,
        image_format="WEBP",
        alt_text="Minimalist chair in empty studio",
        caption="",
        target_keyword="office chair",
        page_heading="",
        surrounding_text="",
        has_image_schema=False,
        license_url=None,
        creator_name=None,
        max_image_preview_large=True,
    )
    resp_deg = engine.audit_visual_search(req_deg)
    assert resp_deg.readiness.tier == VisualReadinessTier.DEGRADED
    assert 50.0 <= resp_deg.readiness.composite_score < 70.0

    # 4. CRITICAL Tier (< 50.0)
    req_crit = VisualSearchAuditRequest(
        image_url="https://example.com/images/IMG_0001.jpg",
        image_width=250,
        image_height=250,
        image_format="JPEG",
        alt_text="",
        caption="",
        target_keyword="",
        page_heading="",
        surrounding_text="Explicit nsfw and violence content",
        has_image_schema=False,
        license_url=None,
        creator_name=None,
        max_image_preview_large=False,
    )
    resp_crit = engine.audit_visual_search(req_crit)
    assert resp_crit.readiness.tier == VisualReadinessTier.CRITICAL
    assert resp_crit.readiness.composite_score < 50.0
    assert resp_crit.safesearch_compliant is False


def test_align_context_standard_and_truncation():
    engine = EnterpriseVisualSearchEngine()

    req = ContextAlignmentRequest(
        filename="IMG_9921.JPG",
        alt_text="image of chair",
        caption="",
        target_keyword="modern ergonomic mesh office chair",
        heading="Top Ergonomic Office Furniture",
        surrounding_text="Here is our analysis of the modern ergonomic mesh office chair.",
    )
    resp = engine.align_context(req)
    assert resp.optimized_filename.endswith(".webp")
    assert "modern" in resp.optimized_filename
    assert "chair" in resp.optimized_filename
    assert "Modern Ergonomic Mesh Office Chair" in resp.optimized_alt_text
    assert "Figure:" in resp.optimized_caption

    # Truncation when keyword + heading is very long (>125 chars)
    long_kw = "Extraordinary multi-functional hyper-adjustable ultra-comfortable executive orthopedic ergonomic conference room mesh task chair with pneumatic lumbar support"
    req_long = ContextAlignmentRequest(
        filename="camera.jpg",
        alt_text="chair",
        caption="",
        target_keyword=long_kw,
        heading="Comprehensive Orthopedic Seating Review for Executive Conference Rooms",
        surrounding_text="",
    )
    resp_long = engine.align_context(req_long)
    assert len(resp_long.optimized_alt_text) <= 125
    assert resp_long.optimized_alt_text.endswith("...")

    # Empty target keyword (exercises tokens fallback ['visual', 'asset'])
    req_empty_kw = ContextAlignmentRequest(
        filename="img.jpg",
        alt_text="",
        caption="",
        target_keyword="   ",
        heading="",
        surrounding_text="",
    )
    resp_empty_kw = engine.align_context(req_empty_kw)
    assert resp_empty_kw.optimized_filename == "visual-asset.webp"


def test_get_standards_catalog():
    engine = EnterpriseVisualSearchEngine()
    standards = engine.get_standards_catalog()
    assert standards.google_discover_standards["minimum_width_px"] == 1200
    assert "max-image-preview:large" in standards.google_discover_standards["required_robots_directive"]
    assert "AVIF (Next-Gen Compression)" in standards.recommended_image_formats
    assert "ImageObject" in standards.licensable_badge_requirements["required_schema_type"]


# ==============================================================================
# REST API Endpoint Tests (Integration & Error Simulation)
# ==============================================================================

def test_api_audit_visual_search_success_and_error():
    payload = {
        "image_url": "https://example.com/chair.webp",
        "image_width": 1200,
        "image_height": 675,
        "image_format": "WEBP",
        "alt_text": "Ergonomic mesh office chair in modern studio",
        "caption": "Ergonomic office chair overview",
        "target_keyword": "ergonomic chair",
        "page_heading": "Best Ergonomic Chairs",
        "surrounding_text": "High quality office furniture for developers.",
        "has_image_schema": True,
        "license_url": "https://example.com/license",
        "creator_name": "Studio Lab",
        "max_image_preview_large": True,
    }
    response = client.post("/api/v1/visual-search/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["discover_eligible"] is True
    assert data["readiness"]["composite_score"] > 80.0

    # Error simulation
    with patch.object(EnterpriseVisualSearchEngine, "audit_visual_search", side_effect=Exception("Audit pipeline failure")):
        err_resp = client.post("/api/v1/visual-search/audit", json=payload)
        assert err_resp.status_code == 400
        assert "Audit pipeline failure" in err_resp.json()["detail"]


def test_api_generate_schema_success_and_error():
    payload = {
        "content_url": "https://example.com/photo.webp",
        "name": "Executive Office Chair",
        "caption": "Executive chair in leather finish",
        "width": 1600,
        "height": 900,
        "creator_name": "Design Corp",
        "creator_type": "Organization",
        "license_url": "https://example.com/licensing",
        "acquire_license_page": "https://example.com/licensing/buy",
        "representative_of_page": True,
        "about_entities": ["Office Chair"],
    }
    response = client.post("/api/v1/visual-search/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["has_licensing_badge_markup"] is True
    assert data["schema_json_ld"]["@type"] == "ImageObject"

    # Error simulation
    with patch.object(EnterpriseVisualSearchEngine, "generate_image_object_schema", side_effect=Exception("Schema generation failure")):
        err_resp = client.post("/api/v1/visual-search/generate-schema", json=payload)
        assert err_resp.status_code == 400
        assert "Schema generation failure" in err_resp.json()["detail"]


def test_api_multi_search_variations_success_and_error():
    payload = {
        "primary_entity": "linen blazer",
        "attributes": {"color": "beige", "fit": "oversized"},
        "target_query": "casual linen blazer",
    }
    response = client.post("/api/v1/visual-search/multi-search-variations", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["total_variations"] >= 10
    assert data["primary_entity"] == "linen blazer"

    # Error simulation
    with patch.object(EnterpriseVisualSearchEngine, "generate_multi_search_variations", side_effect=Exception("MultiSearch failure")):
        err_resp = client.post("/api/v1/visual-search/multi-search-variations", json=payload)
        assert err_resp.status_code == 400
        assert "MultiSearch failure" in err_resp.json()["detail"]


def test_api_align_context_success_and_error():
    payload = {
        "filename": "IMG_4412.JPG",
        "alt_text": "photo of jacket",
        "caption": "jacket photo",
        "target_keyword": "wool winter jacket",
        "heading": "Warmest Winter Coats",
        "surrounding_text": "We review the best wool winter jackets for freezing weather.",
    }
    response = client.post("/api/v1/visual-search/align-context", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["optimized_filename"].endswith(".webp")
    assert "wool" in data["optimized_filename"]

    # Error simulation
    with patch.object(EnterpriseVisualSearchEngine, "align_context", side_effect=Exception("Context alignment failure")):
        err_resp = client.post("/api/v1/visual-search/align-context", json=payload)
        assert err_resp.status_code == 400
        assert "Context alignment failure" in err_resp.json()["detail"]


def test_api_standards_success_and_error():
    response = client.get("/api/v1/visual-search/standards")
    assert response.status_code == 200
    data = response.json()
    assert data["google_discover_standards"]["minimum_width_px"] == 1200

    # Error simulation
    with patch.object(EnterpriseVisualSearchEngine, "get_standards_catalog", side_effect=Exception("Standards fetch failure")):
        err_resp = client.get("/api/v1/visual-search/standards")
        assert err_resp.status_code == 500
        assert err_resp.json()["detail"] == "Failed to retrieve visual search standards."
        assert "Standards fetch failure" not in err_resp.text
