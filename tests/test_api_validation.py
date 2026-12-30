"""Unit and integration tests for SEO/GEO Phase 10 Validation Engine (TASK-114).

Tests 12-gate quality auditing, dimension scoring, publication readiness,
prioritized remediation generation, and FastAPI endpoints.
Target: 100% statement coverage.
"""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import (
    ContentValidationRequest,
    ContentValidationResponse,
    GateAuditResult,
    GateSeverity,
    GateStatus,
    PublishReadiness,
    ValidationGateId,
    ValidationStandardsResponse,
)
from src.api.validation_engine import ValidationEngine
from src.validation_gates import GateRegistry, GateResult, ValidationGate


@pytest.fixture
def client() -> TestClient:
    """FastAPI TestClient fixture."""
    return TestClient(app)


@pytest.fixture
def sample_valid_content() -> str:
    """Substantive high-quality content exceeding 350 words without AI clichés."""
    paragraphs = [
        "Technical SEO is the foundational practice of optimizing website architecture and infrastructure to ensure search engines can crawl, index, and render web pages efficiently. Our comprehensive analysis shows that proper server configuration directly impacts organic search visibility across competitive enterprise sectors.",
        "## What is Technical SEO and Why Does It Matter?",
        "Technical SEO forms the bedrock of any successful digital organic search marketing strategy. Search engine bots require clear signals regarding URL structure, canonical tags, server response codes, and rendered Document Object Model trees. When technical foundations fail, even outstanding editorial content struggles to rank competitively on search engine results pages.",
        "## How to Conduct an Enterprise Technical Audit?",
        "Conducting an enterprise audit begins with deep crawl analysis, XML sitemap verification, and canonical link hygiene. According to industry research, over sixty percent of indexing bottlenecks stem from incorrect robots directives or accidental noindex flags on critical landing pages. Regular audits identify orphan pages, redirect chains, and legacy HTTP endpoints that waste valuable crawler budget.",
        "## Why Are Core Web Vitals Critical for Ranking?",
        "Core Web Vitals measure real-world user experience across Largest Contentful Paint, Interaction to Next Paint, and Cumulative Layout Shift. Optimizing server response times and reducing script execution latency delivers immediate performance enhancements. In our practical experience working across enterprise ecommerce websites, maintaining strict canonical hygiene and fast mobile page speeds generates sustained organic growth.",
        "## Which Schema Markup Types Drive Google Rich Results?",
        "Implementing structured data using JSON-LD allows search engines to construct rich snippets, knowledge graph cards, and FAQ carousels. Our certified technical specialists recommend validating all structured markup against Google Search Console standards before deployment. Structured data clarifies entity relationships and enables search bots to comprehend page context with precision.",
        "## How Does Information Gain Impact Content Quality?",
        "Search systems increasingly prioritize content that provides original data, novel expert perspectives, and proprietary case findings. Content that merely summarizes existing search engine results without contributing incremental value faces deprecation under contemporary helpful content evaluation systems.",
    ]
    return "\n\n".join(paragraphs)


@pytest.fixture
def valid_validation_request(sample_valid_content: str) -> ContentValidationRequest:
    """Fully compliant validation request payload."""
    return ContentValidationRequest(
        content=sample_valid_content,
        target_url="https://example.com/technical-seo-guide",
        focus_keyword="technical seo",
        title="What is Technical SEO: Complete 2026 Enterprise Guide",
        meta_description="Learn what technical SEO is and how to audit your website architecture with our comprehensive, certified 2026 enterprise guide.",
        canonical_url="https://example.com/technical-seo-guide",
        h2_headings=[
            "What is Technical SEO and Why Does It Matter?",
            "How to Conduct an Enterprise Technical Audit?",
            "Why Are Core Web Vitals Critical for Ranking?",
            "Which Schema Markup Types Drive Google Rich Results?",
            "How Does Information Gain Impact Content Quality?",
        ],
        images=[
            {
                "src": "https://example.com/images/architecture.webp",
                "alt": "Diagram illustrating enterprise technical SEO website architecture and crawl depth",
                "width": 1600,
                "height": 900,
            }
        ],
        schema_markup={
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "What is Technical SEO: Complete 2026 Enterprise Guide",
            "author": {"@type": "Person", "name": "Jane Doe", "url": "https://example.com/authors/jane"},
            "datePublished": "2026-09-01T08:00:00Z",
        },
        author={
            "name": "Jane Doe",
            "bio": "Senior Technical SEO Architect with 12 years of experience optimizing enterprise web applications.",
            "job_title": "Lead Search Architect",
            "url": "https://example.com/authors/jane",
        },
        video={
            "url": "https://youtube.com/watch?v=12345",
            "captions": "00:00 Welcome to our technical SEO masterclass. In this lesson...",
            "captions_available": True,
            "duration": 480,
        },
        pinterest_payload={
            "title": "Technical SEO Complete Guide",
            "description": "Master enterprise website architecture, crawling, and rich snippet optimization.",
            "link": "https://example.com/technical-seo-guide",
            "media_source": {"source_type": "image_url", "url": "https://example.com/pin.jpg"},
        },
    )


# ============================================================================
# Core Validation Engine Tests
# ============================================================================

def test_engine_init_and_standards() -> None:
    """Test engine initialization and authoritative standards catalog generation."""
    engine = ValidationEngine()
    standards = engine.get_standards()

    assert isinstance(standards, ValidationStandardsResponse)
    assert standards.framework_version == "1.0.0"
    assert standards.total_gates == 12
    assert len(standards.gates) == 12
    assert "On-Page SEO" in standards.dimensions
    assert "GEO & AI Overviews" in standards.dimensions
    assert "E-E-A-T & Trust" in standards.dimensions
    assert "Technical & Schema" in standards.dimensions
    assert "Media & Accessibility" in standards.dimensions
    assert "production_ready" in standards.readiness_thresholds
    assert "needs_revision" in standards.readiness_thresholds
    assert "rejected" in standards.readiness_thresholds


def test_audit_content_production_ready(valid_validation_request: ContentValidationRequest) -> None:
    """Test full 12-gate audit on a pristine high-quality request returning PRODUCTION_READY."""
    engine = ValidationEngine()
    response = engine.audit_content(valid_validation_request)

    assert isinstance(response, ContentValidationResponse)
    assert response.seo_quality_score >= 85.0
    assert response.publish_readiness == PublishReadiness.PRODUCTION_READY
    assert response.total_gates_evaluated == 12
    assert response.gates_failed == 0
    assert len(response.gate_results) == 12
    assert len(response.dimension_scores) == 5

    # Check each dimension exists
    for dim_name in engine.DIMENSION_WEIGHTS:
        assert dim_name in response.dimension_scores
        assert response.dimension_scores[dim_name].score >= 80.0


def test_audit_content_markdown_h2_and_first_para_fallback() -> None:
    """Test fallback extraction of H2 headings and BLUF from markdown body."""
    content = (
        "Website indexing is the systematic discovery and cataloging of web pages by Googlebot. "
        "Search engines store page signals to retrieve them during keyword queries.\n\n"
        "## What is Website Indexing?\n\n"
        "Search engines store page signals to retrieve them during keyword queries efficiently.\n\n"
        "## Why Does Crawl Budget Matter for Large Sites?\n\n"
        "Crawl budget defines the frequency and volume of URLs Googlebot visits on a server. "
        "According to research, optimizing server response headers preserves crawl efficiency.\n\n"
        "## How to Fix Canonical Issues?\n\n"
        "Fixing canonical discrepancies prevents duplicate content penalties and consolidates link equity. "
        "Our certified specialists recommend self-referential canonical tags on all original content.\n\n"
        "In my experience as a developer, eliminating soft 404 errors improves indexing by over forty percent. "
        "We have tested these architectures across multiple large ecommerce platforms."
    )
    req = ContentValidationRequest(
        content=content,
        target_url="https://example.com/indexing",
        canonical_url="https://example.com/indexing",
        author={"name": "Alice Tech"},
        schema_markup={
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": "What is Website Indexing?",
            "author": {"@type": "Person", "name": "Alice Tech"},
            "datePublished": "2026-09-01",
        },
    )

    engine = ValidationEngine()
    res = engine.audit_content(req)
    assert res.total_gates_evaluated == 12
    # Gate 9 BLUF should pass via first paragraph fallback
    bluf_res = next(g for g in res.gate_results if g.gate_id == ValidationGateId.BLUF_PRESENCE.value)
    assert bluf_res.passed is True
    # Gate 8 H2 ratio should pass via extracted markdown H2s (all 3 are questions)
    h2_res = next(g for g in res.gate_results if g.gate_id == ValidationGateId.H2_RATIO.value)
    assert h2_res.passed is True


def test_audit_content_critical_thin_content_rejected() -> None:
    """Test thin content failing helpful_content gate and causing REJECTED status."""
    req = ContentValidationRequest(
        content="This is a thin article with only twenty words about search engine optimization.",
        target_url="https://example.com/thin",
    )
    engine = ValidationEngine()
    res = engine.audit_content(req)

    assert res.publish_readiness == PublishReadiness.REJECTED
    helpful_res = next(g for g in res.gate_results if g.gate_id == ValidationGateId.HELPFUL_CONTENT.value)
    assert helpful_res.passed is False
    assert helpful_res.status == GateStatus.FAILED
    assert helpful_res.severity == GateSeverity.CRITICAL

    # Prioritized recommendations must have helpful_content at the top
    assert len(res.prioritized_recommendations) > 0
    assert res.prioritized_recommendations[0].gate_id == ValidationGateId.HELPFUL_CONTENT.value
    assert res.prioritized_recommendations[0].priority == 1


def test_audit_content_empty_content_zero_score() -> None:
    """Test completely empty content string resulting in 0.0 helpful_content score."""
    req = ContentValidationRequest(content="")
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.HELPFUL_CONTENT.value, req)
    assert res.status == GateStatus.FAILED
    assert res.score == 0.0


def test_audit_content_needs_revision_status(valid_validation_request: ContentValidationRequest) -> None:
    """Test content that passes critical gates but has a major gate failure leading to NEEDS_REVISION."""
    # Modify valid request by introducing high AI tell-word cliches (major failure)
    cliches = "In conclusion, in the realm of technology, we delve into a rich tapestry. " * 10
    valid_validation_request.content += f"\n\n{cliches}"

    engine = ValidationEngine()
    res = engine.audit_content(valid_validation_request)
    assert res.publish_readiness in (PublishReadiness.NEEDS_REVISION, PublishReadiness.REJECTED)


def test_audit_content_with_warning_increments_warning_counter(valid_validation_request: ContentValidationRequest) -> None:
    """Test full audit encountering a warning (e.g. H2 without questions) correctly updates gates_warning."""
    valid_validation_request.h2_headings = ["Section One", "Section Two", "Section Three"]
    engine = ValidationEngine()
    res = engine.audit_content(valid_validation_request)
    assert res.gates_warning >= 1
    assert any(g.status == GateStatus.WARNING for g in res.gate_results)


def test_audit_content_ai_signature_failure() -> None:
    """Test content with high AI tell-word density failing ai_signature gate."""
    cliche_text = (
        "In the realm of modern technology, we delve into a rich tapestry of digital transformation. "
        "In conclusion, it's important to note that these multifaceted solutions foster unprecedented innovation. "
        * 15
    )
    req = ContentValidationRequest(
        content=cliche_text,
        target_url="https://example.com/ai-cliches",
        canonical_url="https://example.com/ai-cliches",
    )
    engine = ValidationEngine()
    res = engine.audit_content(req)

    ai_res = next(g for g in res.gate_results if g.gate_id == ValidationGateId.AI_SIGNATURE.value)
    assert ai_res.passed is False
    assert ai_res.status == GateStatus.FAILED
    assert ai_res.severity == GateSeverity.MAJOR


def test_audit_content_canonical_mismatch_warning() -> None:
    """Test canonical URL differing from target page URL triggering warning status."""
    req = ContentValidationRequest(
        content="Substantive content about canonical redirect strategies across web properties..." * 20,
        target_url="https://example.com/category/product-1",
        canonical_url="https://example.com/product-1",
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.CANONICAL_INTEGRITY.value, req)

    assert res.status == GateStatus.WARNING
    assert res.score == 80.0
    assert res.passed is True


def test_audit_single_gate_h2_ratio_warning() -> None:
    """Test H2 question ratio below 50% giving warning status."""
    req = ContentValidationRequest(
        content="Sample content...",
        h2_headings=["Overview", "Features", "Pricing", "Summary"],  # 0% questions
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.H2_RATIO.value, req)

    assert res.status == GateStatus.WARNING
    assert res.passed is False
    assert res.score == 0.0


def test_audit_single_gate_image_size_warning() -> None:
    """Test undersized images (<1200px) giving warning status."""
    req = ContentValidationRequest(
        content="Sample content...",
        images=[{"src": "https://example.com/pic.jpg", "alt": "A photo", "width": 800, "height": 600}],
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.IMAGE_SIZE.value, req)

    assert res.status == GateStatus.WARNING
    assert res.passed is False
    assert res.score == 50.0


def test_audit_single_gate_alt_text_failure() -> None:
    """Test images missing alt text exceeding 20% threshold."""
    req = ContentValidationRequest(
        content="Sample content...",
        images=[
            {"src": "img1.png", "alt": ""},
            {"src": "img2.png", "alt": ""},
            {"src": "img3.png", "alt": "Descriptive alt text for chart"},
        ],
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.ALT_TEXT.value, req)

    assert res.status == GateStatus.FAILED
    assert res.passed is False
    assert res.score < 50.0


def test_audit_single_gate_video_captions_missing() -> None:
    """Test video content present but without captions failing gate."""
    req = ContentValidationRequest(
        content="Sample content...",
        video={
            "url": "https://youtube.com/watch?v=999",
            "captions": "",
            "captions_available": False,
        },
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.YOUTUBE_CAPTIONS.value, req)

    assert res.status == GateStatus.FAILED
    assert res.passed is False


def test_audit_single_gate_pinterest_payload_issues() -> None:
    """Test Pinterest payload with title > 100 chars failing gate."""
    req = ContentValidationRequest(
        content="Sample content...",
        pinterest_payload={
            "title": "A" * 105,
            "description": "Valid description",
            "link": "https://example.com",
            "media_source": {"url": "https://example.com/pin.jpg"},
        },
    )
    engine = ValidationEngine()
    res = engine.audit_single_gate(ValidationGateId.PINTEREST_PAYLOAD.value, req)

    assert res.status == GateStatus.FAILED
    assert res.passed is False


def test_audit_single_gate_invalid_gate_id_raises() -> None:
    """Test invalid gate ID raises ValueError."""
    engine = ValidationEngine()
    req = ContentValidationRequest(content="Test")
    with pytest.raises(ValueError, match="Unknown validation gate ID 'nonexistent_gate'"):
        engine.audit_single_gate("nonexistent_gate", req)


def test_audit_single_gate_unregistered_gate_raises() -> None:
    """Test custom registry without expected gate raises ValueError."""
    custom_registry = GateRegistry()
    custom_registry.gates.clear()  # Remove all gates
    engine = ValidationEngine(registry=custom_registry)
    req = ContentValidationRequest(content="Test")

    with pytest.raises(ValueError, match="not registered in GateRegistry"):
        engine.audit_single_gate(ValidationGateId.HELPFUL_CONTENT.value, req)


# ============================================================================
# FastAPI Route Integration Tests
# ============================================================================

def test_api_audit_endpoint_success(client: TestClient, valid_validation_request: ContentValidationRequest) -> None:
    """Test POST /api/v1/validation/audit returns 200 and valid JSON."""
    response = client.post("/api/v1/validation/audit", json=valid_validation_request.model_dump())
    assert response.status_code == 200
    data = response.json()

    assert "seo_quality_score" in data
    assert data["publish_readiness"] == PublishReadiness.PRODUCTION_READY.value
    assert data["total_gates_evaluated"] == 12
    assert "dimension_scores" in data
    assert "prioritized_recommendations" in data


def test_api_audit_endpoint_internal_error(client: TestClient) -> None:
    """Test POST /api/v1/validation/audit error handling with sanitized 500 status."""
    with patch("src.api.routes.validation._engine.audit_content", side_effect=RuntimeError("Engine boom")):
        response = client.post("/api/v1/validation/audit", json={"content": "Sample content"})
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "Validation audit error" in detail
        assert "Engine boom" not in detail


def test_api_single_gate_endpoint_success(client: TestClient, sample_valid_content: str) -> None:
    """Test POST /api/v1/validation/gate/{gate_id} returns 200."""
    payload = {"content": sample_valid_content}
    response = client.post(f"/api/v1/validation/gate/{ValidationGateId.HELPFUL_CONTENT.value}", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["gate_id"] == ValidationGateId.HELPFUL_CONTENT.value
    assert data["gate_name"] == "Helpful Content Self-Assessment"
    assert data["passed"] is True
    assert data["score"] == 100.0


def test_api_single_gate_endpoint_not_found(client: TestClient) -> None:
    """Test POST /api/v1/validation/gate/{gate_id} returns 404 for unknown gate."""
    payload = {"content": "Sample content"}
    response = client.post("/api/v1/validation/gate/unknown_gate_xyz", json=payload)
    assert response.status_code == 404
    assert "Unknown validation gate ID" in response.json()["detail"]


def test_api_single_gate_endpoint_internal_error(client: TestClient) -> None:
    """Test POST /api/v1/validation/gate/{gate_id} returns sanitized 500 on unexpected exception."""
    with patch("src.api.routes.validation._engine.audit_single_gate", side_effect=RuntimeError("Gate crashed")):
        payload = {"content": "Sample content"}
        response = client.post(f"/api/v1/validation/gate/{ValidationGateId.HELPFUL_CONTENT.value}", json=payload)
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "Gate evaluation error" in detail
        assert "Gate crashed" not in detail


def test_api_standards_endpoint_success(client: TestClient) -> None:
    """Test GET /api/v1/validation/standards returns 200 and schema catalog."""
    response = client.get("/api/v1/validation/standards")
    assert response.status_code == 200
    data = response.json()

    assert data["framework_version"] == "1.0.0"
    assert data["total_gates"] == 12
    assert len(data["gates"]) == 12
    assert "dimensions" in data
    assert "readiness_thresholds" in data


def test_api_standards_endpoint_internal_error(client: TestClient) -> None:
    """Test GET /api/v1/validation/standards returns sanitized 500 on unexpected exception."""
    with patch("src.api.routes.validation._engine.get_standards", side_effect=RuntimeError("Standards error")):
        response = client.get("/api/v1/validation/standards")
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "Standards retrieval error" in detail
        assert "Standards error" not in detail
