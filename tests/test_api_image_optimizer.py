"""Unit and Integration Tests for Next-Gen Image Optimization & CLS Engine (TASK-108).

Validates format conversion savings, CLS unsized media risk attribution, LCP priority loading heuristics,
responsive <picture> markup synthesis, server-side content negotiation rule generation, and REST endpoints.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.image_optimizer_engine import ImageOptimizerEngine
from src.api.main import app
from src.api.schemas import (
    ImageAuditItem,
    ImageAuditRequest,
    ImageFetchPriority,
    ImageFormat,
    ImageLoadingStrategy,
    ImageRiskLevel,
    ImageServerRulesRequest,
    ResponsiveMarkupRequest,
)

client = TestClient(app)
engine = ImageOptimizerEngine()


# ==============================================================================
# 1. UNIT TESTS: Format Detection & Classification
# ==============================================================================


def test_detect_format_declared():
    """Declared format takes precedence over URL extension."""
    fmt = engine.detect_format("https://example.com/asset.jpg", ImageFormat.AVIF)
    assert fmt == ImageFormat.AVIF


def test_detect_format_extensions():
    """Infers correct ImageFormat from URL path extensions."""
    assert engine.detect_format("https://example.com/photo.jpg") == ImageFormat.JPEG
    assert engine.detect_format("https://example.com/photo.jpeg?v=1.0#hero") == ImageFormat.JPEG
    assert engine.detect_format("/static/logo.png") == ImageFormat.PNG
    assert engine.detect_format("https://cdn.example.com/anim.gif") == ImageFormat.GIF
    assert engine.detect_format("hero.webp") == ImageFormat.WEBP
    assert engine.detect_format("banner.avif") == ImageFormat.AVIF
    assert engine.detect_format("vector.svg") == ImageFormat.SVG
    assert engine.detect_format("noext") == ImageFormat.UNKNOWN


# ==============================================================================
# 2. UNIT TESTS: Single Image Evaluation & Heuristics
# ==============================================================================


def test_evaluate_single_image_legacy_format_and_savings():
    """Legacy JPEG triggers conversion advice and savings projection."""
    item = ImageAuditItem(
        url="https://example.com/hero.jpg",
        format=ImageFormat.JPEG,
        width=1200,
        height=630,
        file_size_bytes=200_000,
        alt_text="Enterprise SEO Audit Dashboard",
        is_hero_lcp=True,
        loading=ImageLoadingStrategy.EAGER,
        fetchpriority=ImageFetchPriority.HIGH,
    )
    result = engine.evaluate_single_image(item)

    assert result.format == ImageFormat.JPEG
    assert result.suggested_format == ImageFormat.AVIF
    assert result.potential_savings_bytes == 100_000  # 50% of 200,000
    assert any("Legacy format (JPEG)" in issue for issue in result.issues)


def test_evaluate_single_image_gif_savings():
    """GIF triggers video or animated WebP conversion with 80% savings."""
    item = ImageAuditItem(
        url="https://example.com/demo.gif",
        file_size_bytes=1_000_000,
        width=800,
        height=600,
        alt_text="Workflow execution demo",
    )
    result = engine.evaluate_single_image(item)

    assert result.format == ImageFormat.GIF
    assert result.potential_savings_bytes == 800_000  # 80% savings
    assert any("Legacy GIF format" in issue for issue in result.issues)


def test_evaluate_single_image_cls_unsized_risk():
    """Missing explicit width and height attributes triggers CLS risk issue."""
    item = ImageAuditItem(
        url="https://example.com/banner.avif",
        format=ImageFormat.AVIF,
        width=None,
        height=None,
        has_aspect_ratio=False,
        alt_text="Product Banner",
    )
    result = engine.evaluate_single_image(item)
    assert any("Missing explicit HTML width and height attributes" in issue for issue in result.issues)


def test_evaluate_single_image_incomplete_dimensions():
    """Providing only width or only height triggers incomplete dimension issue."""
    item = ImageAuditItem(
        url="https://example.com/banner.avif",
        format=ImageFormat.AVIF,
        width=800,
        height=None,
        alt_text="Product Banner",
    )
    result = engine.evaluate_single_image(item)
    assert any("Incomplete dimension attributes" in issue for issue in result.issues)


def test_evaluate_single_image_aspect_ratio_exemption():
    """Defining CSS aspect-ratio prevents CLS warning even without explicit HTML dimensions."""
    item = ImageAuditItem(
        url="https://example.com/banner.avif",
        format=ImageFormat.AVIF,
        width=None,
        height=None,
        has_aspect_ratio=True,
        alt_text="Product Banner",
        loading=ImageLoadingStrategy.LAZY,
    )
    result = engine.evaluate_single_image(item)
    assert not any("Missing explicit HTML width and height" in issue for issue in result.issues)


def test_evaluate_single_image_oversized_delivery():
    """Natural width > 2.2x display width flags oversized image delivery."""
    item = ImageAuditItem(
        url="https://example.com/card.webp",
        format=ImageFormat.WEBP,
        width=300,
        height=200,
        natural_width=1200,
        natural_height=800,
        alt_text="Feature card",
        loading=ImageLoadingStrategy.LAZY,
    )
    result = engine.evaluate_single_image(item)
    assert any("Oversized image delivery" in issue for issue in result.issues)


def test_evaluate_single_image_viewport_oversized():
    """Natural width > 2.5x viewport width flags responsive srcset necessity."""
    item = ImageAuditItem(
        url="https://example.com/giant.webp",
        format=ImageFormat.WEBP,
        natural_width=3500,
        alt_text="Panoramic view",
        loading=ImageLoadingStrategy.LAZY,
    )
    result = engine.evaluate_single_image(item, viewport_width=1000)
    assert any("significantly exceeds viewport width" in issue for issue in result.issues)


def test_evaluate_single_image_hero_lcp_anti_patterns():
    """Hero image with loading='lazy' and lacking fetchpriority='high' triggers LCP warnings."""
    item = ImageAuditItem(
        url="https://example.com/hero.avif",
        format=ImageFormat.AVIF,
        width=1920,
        height=1080,
        is_hero_lcp=True,
        loading=ImageLoadingStrategy.LAZY,
        fetchpriority=ImageFetchPriority.AUTO,
        alt_text="Hero banner",
    )
    result = engine.evaluate_single_image(item)
    assert any("Critical LCP Anti-pattern" in issue for issue in result.issues)
    assert any("missing fetchpriority='high'" in issue for issue in result.issues)


def test_evaluate_single_image_offscreen_anti_patterns():
    """Below-the-fold image lacking loading='lazy' and having fetchpriority='high' flags bandwidth waste."""
    item = ImageAuditItem(
        url="https://example.com/footer.avif",
        format=ImageFormat.AVIF,
        width=400,
        height=300,
        is_hero_lcp=False,
        loading=ImageLoadingStrategy.AUTO,
        fetchpriority=ImageFetchPriority.HIGH,
        alt_text="Footer graphic",
    )
    result = engine.evaluate_single_image(item)
    assert any("lacks loading='lazy'" in issue for issue in result.issues)
    assert any("Non-hero image has fetchpriority='high'" in issue for issue in result.issues)


def test_evaluate_single_image_accessibility_alt_defects():
    """Tests all alt text checks: decorative non-empty, missing, empty, generic placeholder, verbose."""
    # 1. Decorative with non-empty alt
    d_item = ImageAuditItem(
        url="https://example.com/bg.svg",
        format=ImageFormat.SVG,
        is_decorative=True,
        alt_text="Background pattern graphic",
    )
    assert any("Decorative image" in issue for issue in engine.evaluate_single_image(d_item).issues)

    # 2. Missing alt attribute
    missing_alt = ImageAuditItem(url="https://example.com/pic.webp", alt_text=None)
    assert any("Missing alt attribute" in issue for issue in engine.evaluate_single_image(missing_alt).issues)

    # 3. Empty alt on non-decorative
    empty_alt = ImageAuditItem(url="https://example.com/pic.webp", alt_text="   ")
    assert any("Empty alt attribute" in issue for issue in engine.evaluate_single_image(empty_alt).issues)

    # 4. Generic placeholder alt
    generic_alt = ImageAuditItem(url="https://example.com/pic.webp", alt_text="photo")
    assert any("Generic placeholder alt text detected" in issue for issue in engine.evaluate_single_image(generic_alt).issues)

    # 5. Excessively verbose alt (> 150 chars)
    long_alt = ImageAuditItem(url="https://example.com/pic.webp", alt_text="A" * 160)
    assert any("Alt text is excessively verbose" in issue for issue in engine.evaluate_single_image(long_alt).issues)


# ==============================================================================
# 3. UNIT TESTS: Collection Audit & Health Scoring
# ==============================================================================


def test_audit_images_optimal_page():
    """Optimal page with sized modern assets and correct loading strategies scores >= 90."""
    request = ImageAuditRequest(
        page_url="https://example.com/page",
        viewport_width=1200,
        images=[
            ImageAuditItem(
                url="https://example.com/hero.avif",
                format=ImageFormat.AVIF,
                width=1200,
                height=630,
                file_size_bytes=50_000,
                alt_text="Leading Enterprise Analytics Dashboard",
                is_hero_lcp=True,
                loading=ImageLoadingStrategy.EAGER,
                fetchpriority=ImageFetchPriority.HIGH,
            ),
            ImageAuditItem(
                url="https://example.com/card.webp",
                format=ImageFormat.WEBP,
                width=400,
                height=300,
                file_size_bytes=20_000,
                alt_text="Analytics Growth Chart Illustration",
                is_hero_lcp=False,
                loading=ImageLoadingStrategy.LAZY,
                fetchpriority=ImageFetchPriority.AUTO,
            ),
        ],
    )
    response = engine.audit_images(request)

    assert response.total_images == 2
    assert response.unsized_images_count == 0
    assert response.cls_risk_score == 0.0
    assert response.hero_lcp_issues_count == 0
    assert response.alt_issues_count == 0
    assert response.image_health_score >= 90.0
    assert response.health_status == ImageRiskLevel.OPTIMAL
    assert any("conforms to Core Web Vitals" in r for r in response.recommendations)


def test_audit_images_degraded_page():
    """Page with legacy formats, unsized images, and LCP anti-patterns scores low."""
    request = ImageAuditRequest(
        page_url="https://example.com/slow-page",
        viewport_width=1200,
        images=[
            # Hero lazy-loaded, unsized, legacy JPEG
            ImageAuditItem(
                url="https://example.com/hero.jpg",
                format=ImageFormat.JPEG,
                width=None,
                height=None,
                file_size_bytes=800_000,
                alt_text="",
                is_hero_lcp=True,
                loading=ImageLoadingStrategy.LAZY,
                fetchpriority=ImageFetchPriority.LOW,
            ),
            # Unsized below-fold PNG with missing alt
            ImageAuditItem(
                url="https://example.com/diagram.png",
                format=ImageFormat.PNG,
                width=None,
                height=None,
                file_size_bytes=500_000,
                alt_text=None,
                is_hero_lcp=False,
                loading=ImageLoadingStrategy.AUTO,
                fetchpriority=ImageFetchPriority.HIGH,
            ),
        ],
    )
    response = engine.audit_images(request)

    assert response.total_images == 2
    assert response.unsized_images_count == 2
    assert response.cls_risk_score > 50.0
    assert response.hero_lcp_issues_count > 0
    assert response.alt_issues_count == 2
    assert response.total_potential_savings_bytes > 400_000
    assert response.potential_savings_percentage > 40.0
    assert response.image_health_score < 60.0
    assert response.health_status in (ImageRiskLevel.DEGRADED, ImageRiskLevel.CRITICAL)
    assert len(response.recommendations) >= 3


def test_audit_images_empty_list():
    """Auditing an empty image list returns neutral safe state."""
    request = ImageAuditRequest(
        page_url="https://example.com/text-only",
        images=[],
    )
    response = engine.audit_images(request)
    assert response.total_images == 0
    assert response.total_bytes == 0
    assert response.image_health_score == 100.0
    assert response.health_status == ImageRiskLevel.OPTIMAL


# ==============================================================================
# 4. UNIT TESTS: Responsive Markup Synthesis
# ==============================================================================


def test_generate_responsive_markup_hero():
    """Synthesizes picture markup, aspect ratio, and preload tag for hero image."""
    request = ResponsiveMarkupRequest(
        src="https://example.com/images/hero.jpg",
        alt="Core Web Vitals Metrics",
        width=1920,
        height=1080,
        is_hero=True,
        breakpoints=[480, 768, 1200, 1920],
        sizes="(max-width: 1200px) 100vw, 1200px",
    )
    response = engine.generate_responsive_markup(request)

    assert "<picture>" in response.picture_html
    assert 'type="image/avif"' in response.picture_html
    assert 'type="image/webp"' in response.picture_html
    assert 'loading="eager"' in response.picture_html
    assert 'fetchpriority="high"' in response.picture_html
    assert response.css_aspect_ratio == "aspect-ratio: 16 / 9;"
    assert response.preload_link_tag is not None
    assert 'rel="preload"' in response.preload_link_tag
    assert 'type="image/avif"' in response.preload_link_tag
    assert "480w" in response.avif_srcset
    assert "1920w" in response.webp_srcset


def test_generate_responsive_markup_non_hero():
    """Non-hero image generates lazy loading markup with no preload link."""
    request = ResponsiveMarkupRequest(
        src="/assets/product.png",
        alt="Product View",
        width=800,
        height=600,
        is_hero=False,
    )
    response = engine.generate_responsive_markup(request)

    assert 'loading="lazy"' in response.picture_html
    assert 'decoding="async"' in response.picture_html
    assert response.preload_link_tag is None
    assert response.css_aspect_ratio == "aspect-ratio: 4 / 3;"


# ==============================================================================
# 5. UNIT TESTS: Server Rule Generation & Standards
# ==============================================================================


def test_generate_server_rules_nginx():
    """Generates valid Nginx content negotiation block."""
    request = ImageServerRulesRequest(server_type="nginx", media_path_prefix="/media/")
    response = engine.generate_server_rules(request)
    assert response.server_type == "nginx"
    assert "$webp_suffix" in response.config_content
    assert "location /media/" in response.config_content
    assert "Vary Accept" in response.config_content


def test_generate_server_rules_apache():
    """Generates valid Apache .htaccess rewrite rules."""
    request = ImageServerRulesRequest(server_type="apache", media_path_prefix="/uploads/")
    response = engine.generate_server_rules(request)
    assert response.server_type == "apache"
    assert "RewriteEngine On" in response.config_content
    assert "image/avif" in response.config_content
    assert "image/webp" in response.config_content


def test_generate_server_rules_cloudflare():
    """Generates valid Cloudflare Workers script."""
    request = ImageServerRulesRequest(server_type="cloudflare", media_path_prefix="/img/")
    response = engine.generate_server_rules(request)
    assert response.server_type == "cloudflare"
    assert "export default" in response.config_content
    assert "cf: {" in response.config_content


def test_generate_server_rules_unsupported():
    """Unsupported server returns error comment."""
    request = ImageServerRulesRequest(server_type="iis")
    response = engine.generate_server_rules(request)
    assert "Unsupported server type: iis" in response.config_content


def test_get_standards():
    """Returns format benchmarks and Core Web Vitals guidelines."""
    standards = engine.get_standards()
    assert "AVIF" in standards.format_benchmarks["formats"]
    assert "WebP" in standards.format_benchmarks["formats"]
    assert len(standards.lcp_optimization_rules) >= 4
    assert len(standards.cls_prevention_rules) >= 3
    assert len(standards.image_seo_guidelines) >= 4


# ==============================================================================
# 6. INTEGRATION TESTS: REST Endpoints
# ==============================================================================


def test_api_audit_images_success():
    """POST /api/v1/image-optimizer/audit returns 200 OK with valid metrics."""
    payload = {
        "page_url": "https://example.com/landing",
        "viewport_width": 1200,
        "images": [
            {
                "url": "https://example.com/banner.jpg",
                "format": "jpeg",
                "width": 1200,
                "height": 630,
                "file_size_bytes": 150000,
                "alt_text": "Enterprise SEO Platform Banner",
                "is_hero_lcp": True,
                "loading": "eager",
                "fetchpriority": "high",
                "has_aspect_ratio": True,
                "is_decorative": False,
                "issues": [],
                "potential_savings_bytes": 0,
            }
        ],
    }
    response = client.post("/api/v1/image-optimizer/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["page_url"] == "https://example.com/landing"
    assert data["total_images"] == 1
    assert data["image_health_score"] > 80.0
    assert len(data["audited_images"]) == 1


def test_api_audit_images_empty_url_error():
    """POST /api/v1/image-optimizer/audit with empty page_url returns 400 Bad Request."""
    payload = {
        "page_url": "   ",
        "viewport_width": 1200,
        "images": [],
    }
    response = client.post("/api/v1/image-optimizer/audit", json=payload)
    assert response.status_code == 400
    assert "page_url cannot be empty" in response.json()["detail"]


def test_api_generate_markup_success():
    """POST /api/v1/image-optimizer/generate-markup returns 200 OK with <picture> syntax."""
    payload = {
        "src": "https://example.com/images/hero.jpg",
        "alt": "Hero visual",
        "width": 1600,
        "height": 900,
        "is_hero": True,
        "breakpoints": [480, 800, 1600],
    }
    response = client.post("/api/v1/image-optimizer/generate-markup", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "<picture>" in data["picture_html"]
    assert "aspect-ratio: 16 / 9;" == data["css_aspect_ratio"]
    assert data["preload_link_tag"] is not None


def test_api_generate_markup_validation_error():
    """POST /api/v1/image-optimizer/generate-markup with empty src returns 400."""
    payload = {
        "src": "",
        "alt": "Empty src",
        "width": 800,
        "height": 600,
    }
    response = client.post("/api/v1/image-optimizer/generate-markup", json=payload)
    assert response.status_code == 400
    assert "src URL cannot be empty" in response.json()["detail"]


def test_api_generate_rules_success():
    """POST /api/v1/image-optimizer/generate-rules returns 200 OK for valid servers."""
    for s_type in ["nginx", "apache", "cloudflare"]:
        payload = {"server_type": s_type, "media_path_prefix": "/assets/"}
        response = client.post("/api/v1/image-optimizer/generate-rules", json=payload)
        assert response.status_code == 200
        assert response.json()["server_type"] == s_type


def test_api_generate_rules_invalid_server():
    """POST /api/v1/image-optimizer/generate-rules with unsupported server returns 400."""
    payload = {"server_type": "invalid_server", "media_path_prefix": "/assets/"}
    response = client.post("/api/v1/image-optimizer/generate-rules", json=payload)
    assert response.status_code == 400
    assert "Invalid server_type" in response.json()["detail"]


def test_api_standards_endpoint():
    """GET /api/v1/image-optimizer/standards returns 200 OK with full benchmarks."""
    response = client.get("/api/v1/image-optimizer/standards")
    assert response.status_code == 200
    data = response.json()
    assert "format_benchmarks" in data
    assert "lcp_optimization_rules" in data
    assert "cls_prevention_rules" in data
    assert "image_seo_guidelines" in data


def test_api_audit_images_unexpected_error(monkeypatch):
    """POST /api/v1/image-optimizer/audit returns 500 when engine encounters unexpected error."""
    from src.api.routes import image_optimizer as io_route

    def mock_audit(*args, **kwargs):
        raise RuntimeError("Simulated database failure")

    monkeypatch.setattr(io_route.engine, "audit_images", mock_audit)
    payload = {
        "page_url": "https://example.com/test",
        "images": [],
    }
    response = client.post("/api/v1/image-optimizer/audit", json=payload)
    assert response.status_code == 500
    assert "Internal error processing image audit" in response.json()["detail"]


def test_api_generate_markup_unexpected_error(monkeypatch):
    """POST /api/v1/image-optimizer/generate-markup returns 500 on unexpected exception."""
    from src.api.routes import image_optimizer as io_route

    def mock_markup(*args, **kwargs):
        raise RuntimeError("Unexpected markup generation failure")

    monkeypatch.setattr(io_route.engine, "generate_responsive_markup", mock_markup)
    payload = {
        "src": "https://example.com/img.jpg",
        "width": 100,
        "height": 100,
    }
    response = client.post("/api/v1/image-optimizer/generate-markup", json=payload)
    assert response.status_code == 500
    assert "Internal error generating responsive markup" in response.json()["detail"]


def test_api_generate_rules_unexpected_error(monkeypatch):
    """POST /api/v1/image-optimizer/generate-rules returns 500 on unexpected exception."""
    from src.api.routes import image_optimizer as io_route

    def mock_rules(*args, **kwargs):
        raise RuntimeError("Unexpected rule generation failure")

    monkeypatch.setattr(io_route.engine, "generate_server_rules", mock_rules)
    payload = {"server_type": "nginx"}
    response = client.post("/api/v1/image-optimizer/generate-rules", json=payload)
    assert response.status_code == 500
    assert "Internal error generating server rules" in response.json()["detail"]


def test_api_standards_unexpected_error(monkeypatch):
    """GET /api/v1/image-optimizer/standards returns 500 on unexpected exception."""
    from src.api.routes import image_optimizer as io_route

    def mock_standards(*args, **kwargs):
        raise RuntimeError("Unexpected standards retrieval failure")

    monkeypatch.setattr(io_route.engine, "get_standards", mock_standards)
    response = client.get("/api/v1/image-optimizer/standards")
    assert response.status_code == 500
    assert "Internal error retrieving image standards" in response.json()["detail"]


def test_api_generate_markup_zero_or_negative_dimensions():
    """POST /api/v1/image-optimizer/generate-markup with width <= 0 or height <= 0 returns 422 or 400."""
    # Using 0 which might fail Pydantic ge=1 validation with 422, or route logic with 400
    payload = {
        "src": "https://example.com/pic.jpg",
        "alt": "Photo",
        "width": 0,
        "height": 100,
    }
    response = client.post("/api/v1/image-optimizer/generate-markup", json=payload)
    assert response.status_code in (400, 422)


def test_api_generate_rules_empty_server():
    """POST /api/v1/image-optimizer/generate-rules with empty server returns 400."""
    payload = {"server_type": "   "}
    response = client.post("/api/v1/image-optimizer/generate-rules", json=payload)
    assert response.status_code == 400
    assert "server_type cannot be empty" in response.json()["detail"]


