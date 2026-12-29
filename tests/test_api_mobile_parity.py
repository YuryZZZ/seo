"""Comprehensive tests for Mobile-First Indexing, Viewport Configuration & Responsive Web Design Parity Engine (TASK-098)."""

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.api.mobile_parity_engine import MobileParityEngine
from src.api.schemas import (
    MobileAuditRequest,
    MobileAuditResponse,
    MobileFixRequest,
    MobileFixResponse,
    MobileIssue,
    MobileIssueSeverity,
    MobileParityAudit,
    MobileParityRequest,
    MobileParityResponse,
    MobileStandardsResponse,
    MobileUsabilityAudit,
    ViewportMeta,
)
from src.main import app

client = TestClient(app)


# =====================================================================
# Fixtures & HTML Samples
# =====================================================================

COMPLIANT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <title>Authoritative SEO Guide | Enterprise Agency</title>
  <meta name="description" content="Complete enterprise SEO guide for mobile-first indexing and high performance.">
  <link rel="canonical" href="https://example.com/seo-guide">
  <meta name="robots" content="index, follow">
  <script type="application/ld+json">
  {"@context": "https://schema.org", "@type": "Article", "headline": "SEO Guide"}
  </script>
</head>
<body>
  <h1>Authoritative SEO Guide</h1>
  <h2>Core Concepts</h2>
  <p>Comprehensive article explaining how mobile-first indexing works across modern search engines.</p>
  <p>Ensure that all structured data, internal navigation links, and editorial content match identically.</p>
  <div class="table-responsive">
    <table>
      <tr><th>Metric</th><th>Target</th></tr>
      <tr><td>LCP</td><td>2.5s</td></tr>
    </table>
  </div>
  <button type="button" style="min-width: 48px; min-height: 48px;">Submit</button>
  <a href="/internal-page" style="padding: 14px 20px; display: inline-block;">Read More</a>
  <img src="banner.webp" srcset="banner-sm.webp 400w, banner-lg.webp 800w" alt="SEO Banner">
</body>
</html>"""

NON_COMPLIANT_MOBILE_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=1024, initial-scale=0.5, user-scalable=no, maximum-scale=1.0">
  <title>Short Title</title>
  <meta name="description" content="Different snippet for mobile">
  <link rel="canonical" href="https://example.com/mobile-override">
  <meta name="robots" content="noindex, follow">
</head>
<body>
  <h1>Short Mobile View</h1>
  <p>Trimmed down content.</p>
  <div class="modal-overlay">
    <h2>Subscribe to Newsletter</h2>
  </div>
  <div style="position: fixed; width: 100%; height: 100%;">
    <p>Overlay banner</p>
  </div>
  <table>
    <tr><td>Non responsive wide table cell</td></tr>
  </table>
  <button style="width: 20px; height: 20px;">X</button>
  <a class="btn-xs" href="#">Link</a>
  <img src="static.jpg" style="width: 1200px;" alt="Rigid Image">
</body>
</html>"""

DESKTOP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Authoritative SEO Guide | Enterprise Agency</title>
  <meta name="description" content="Complete enterprise SEO guide for mobile-first indexing and high performance.">
  <link rel="canonical" href="https://example.com/seo-guide">
  <meta name="robots" content="index, follow">
  <script type="application/ld+json">
  {"@context": "https://schema.org", "@type": "Article", "headline": "SEO Guide"}
  </script>
</head>
<body>
  <h1>Authoritative SEO Guide</h1>
  <h2>Core Concepts</h2>
  <h3>Heading Level 3</h3>
  <h4>Heading Level 4</h4>
  <p>Comprehensive article explaining how mobile-first indexing works across modern search engines.</p>
  <p>Ensure that all structured data, internal navigation links, and editorial content match identically.</p>
  <p>Extended deep dive into crawling algorithms, responsive layout parity, and touch target ergonomics for enterprise web applications.</p>
  <p>Additional paragraphs providing thorough industry context and statistical research data points.</p>
  <a href="/internal-page-1">Section 1</a>
  <a href="/internal-page-2">Section 2</a>
  <a href="/internal-page-3">Section 3</a>
  <a href="/internal-page-4">Section 4</a>
  <a href="/internal-page-5">Section 5</a>
  <a href="/internal-page-6">Section 6</a>
  <a href="/internal-page-7">Section 7</a>
</body>
</html>"""


# =====================================================================
# Unit Tests: MobileParityEngine
# =====================================================================

class TestMobileParityEngineUnit:
    """Unit tests for MobileParityEngine parsing, audits, diffing, and code generation."""

    def test_parse_viewport_compliant(self):
        """Should parse fully compliant viewport configuration."""
        engine = MobileParityEngine()
        meta = engine.parse_viewport(COMPLIANT_HTML)
        assert meta.has_viewport_tag is True
        assert meta.width == "device-width"
        assert meta.initial_scale == 1.0
        assert meta.viewport_fit == "cover"
        assert meta.is_compliant is True

    def test_parse_viewport_missing(self):
        """Should detect missing viewport tag."""
        engine = MobileParityEngine()
        html = "<html><head><title>No Viewport</title></head><body>Hello</body></html>"
        meta = engine.parse_viewport(html)
        assert meta.has_viewport_tag is False
        assert meta.is_compliant is False

    def test_parse_viewport_empty_input(self):
        """Should handle empty or non-string inputs safely."""
        engine = MobileParityEngine()
        assert engine.parse_viewport("").has_viewport_tag is False
        assert engine.parse_viewport(None).is_compliant is False  # type: ignore

    def test_parse_viewport_fixed_width(self):
        """Should detect fixed pixel width and mark non-compliant."""
        engine = MobileParityEngine()
        html = '<meta name="viewport" content="width=980, initial-scale=1.0">'
        meta = engine.parse_viewport(html)
        assert meta.has_viewport_tag is True
        assert meta.width == "980"
        assert meta.is_compliant is False

    def test_parse_viewport_user_scalable_variations(self):
        """Should correctly detect user-scalable=no, 0, yes, 1."""
        engine = MobileParityEngine()
        # no
        meta_no = engine.parse_viewport('<meta name="viewport" content="width=device-width, user-scalable=no">')
        assert meta_no.user_scalable is False
        assert meta_no.is_compliant is False

        # 0
        meta_zero = engine.parse_viewport('<meta name="viewport" content="width=device-width, user-scalable=0">')
        assert meta_zero.user_scalable is False
        assert meta_zero.is_compliant is False

        # yes
        meta_yes = engine.parse_viewport('<meta name="viewport" content="width=device-width, user-scalable=yes">')
        assert meta_yes.user_scalable is True
        assert meta_yes.is_compliant is True

        # 1
        meta_one = engine.parse_viewport('<meta name="viewport" content="width=device-width, user-scalable=1">')
        assert meta_one.user_scalable is True
        assert meta_one.is_compliant is True

    def test_parse_viewport_maximum_scale_and_minimum_scale(self):
        """Should parse maximum-scale and minimum-scale directives."""
        engine = MobileParityEngine()
        html = '<meta name="viewport" content="width=device-width, initial-scale=1.0, minimum-scale=0.5, maximum-scale=1.5">'
        meta = engine.parse_viewport(html)
        assert meta.minimum_scale == 0.5
        assert meta.maximum_scale == 1.5
        # maximum_scale < 2.0 violates WCAG 1.4.4 resize text
        assert meta.is_compliant is False

    def test_parse_viewport_lone_directive_and_invalid_scales(self):
        """Should handle lone directives and invalid non-float values gracefully."""
        engine = MobileParityEngine()
        html = '<meta name="viewport" content="device-width, initial-scale=invalid, maximum-scale=error, minimum-scale=bad">'
        meta = engine.parse_viewport(html)
        assert meta.has_viewport_tag is True
        assert meta.width == "device-width"
        assert meta.initial_scale is None
        assert meta.maximum_scale is None
        assert meta.minimum_scale is None

    def test_audit_usability_compliant_page(self):
        """Should score compliant page high with 0 critical defects."""
        engine = MobileParityEngine()
        audit = engine.audit_usability(COMPLIANT_HTML)
        assert audit.usability_score >= 80.0
        assert audit.viewport.is_compliant is True
        assert audit.small_touch_targets_count == 0
        assert audit.intrusive_interstitials_count == 0
        assert audit.unresponsive_tables_count == 0
        assert audit.responsive_images_ratio >= 0.7

    def test_audit_usability_defective_page(self):
        """Should detect multiple usability issues and deduct score."""
        engine = MobileParityEngine()
        audit = engine.audit_usability(NON_COMPLIANT_MOBILE_HTML)
        assert audit.usability_score < 70.0
        issue_codes = {issue.code for issue in audit.issues}
        assert "VIEWPORT_FIXED_WIDTH" in issue_codes
        assert "VIEWPORT_ZOOM_DISABLED" in issue_codes
        assert "VIEWPORT_SCALE_SUBOPTIMAL" in issue_codes
        assert "TOUCH_TARGET_TOO_SMALL" in issue_codes
        assert "INTRUSIVE_INTERSTITIAL_DETECTED" in issue_codes
        assert "UNRESPONSIVE_TABLE_DETECTED" in issue_codes
        assert "UNRESPONSIVE_IMAGES" in issue_codes

    def test_audit_usability_responsive_images_variations(self):
        """Should recognize picture tag, fluid css classes, and inline styles as responsive images."""
        engine = MobileParityEngine()
        html = """
        <!DOCTYPE html>
        <html>
        <head><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
        <body>
          <picture><img src="pic.jpg" alt="Picture"></picture>
          <img class="img-fluid" src="fluid.jpg" alt="Fluid">
          <img style="max-width: 100%; height: auto;" src="style.jpg" alt="Style">
          <img style="width: 100%;" src="full.jpg" alt="Full">
        </body>
        </html>
        """
        audit = engine.audit_usability(html)
        assert audit.responsive_images_ratio == 1.0
        assert not any(i.code == "UNRESPONSIVE_IMAGES" for i in audit.issues)

    def test_audit_usability_missing_viewport_penalty(self):
        """Should apply severe penalty for missing viewport meta tag."""
        engine = MobileParityEngine()
        html = "<html><body><h1>Hello World</h1><p>Test page without viewport.</p></body></html>"
        audit = engine.audit_usability(html)
        assert any(i.code == "VIEWPORT_MISSING" for i in audit.issues)
        assert audit.usability_score <= 60.0

    def test_audit_usability_empty_input_raises_value_error(self):
        """Should raise ValueError if empty HTML is passed to audit_usability."""
        engine = MobileParityEngine()
        with pytest.raises(ValueError, match="HTML content cannot be empty"):
            engine.audit_usability("   ")

    def test_audit_parity_identical_pages(self):
        """Should achieve 100.0 parity score for identical HTML."""
        engine = MobileParityEngine()
        parity = engine.audit_parity(COMPLIANT_HTML, COMPLIANT_HTML)
        assert parity.parity_score == 100.0
        assert parity.content_parity_ratio >= 0.95
        assert parity.metadata_parity["title_match"] is True
        assert parity.metadata_parity["meta_description_match"] is True
        assert parity.metadata_parity["canonical_match"] is True
        assert parity.metadata_parity["robots_match"] is True
        assert len(parity.issues) == 0

    def test_audit_parity_discrepancies(self):
        """Should flag word count deficit, missing headings, schemas, and mismatched metadata."""
        engine = MobileParityEngine()
        parity = engine.audit_parity(DESKTOP_HTML, NON_COMPLIANT_MOBILE_HTML)
        assert parity.parity_score < 60.0
        issue_codes = {issue.code for issue in parity.issues}
        assert "CONTENT_DEFICIT_MOBILE" in issue_codes
        assert "HEADINGS_DEFICIT_MOBILE" in issue_codes
        assert "SCHEMA_MISSING_MOBILE" in issue_codes
        assert "INTERNAL_LINKS_REDUCED_MOBILE" in issue_codes
        assert "TITLE_PARITY_MISMATCH" in issue_codes
        assert "META_DESCRIPTION_MISMATCH" in issue_codes
        assert "CANONICAL_PARITY_MISMATCH" in issue_codes
        assert "ROBOTS_DIRECTIVE_MISMATCH" in issue_codes

    def test_audit_parity_empty_inputs_raise_value_error(self):
        """Should raise ValueError if either desktop or mobile HTML is missing."""
        engine = MobileParityEngine()
        with pytest.raises(ValueError, match="Both desktop_html and mobile_html must be non-empty"):
            engine.audit_parity("", COMPLIANT_HTML)
        with pytest.raises(ValueError, match="Both desktop_html and mobile_html must be non-empty"):
            engine.audit_parity(COMPLIANT_HTML, "")

    def test_audit_resource_without_desktop_html(self):
        """Should evaluate mobile-readiness based solely on usability when no desktop HTML is provided."""
        engine = MobileParityEngine()
        req = MobileAuditRequest(html=COMPLIANT_HTML, url="https://example.com/mobile")
        res = engine.audit_resource(req)
        assert res.url == "https://example.com/mobile"
        assert res.parity is None
        assert res.composite_score >= 80.0
        assert res.mobile_ready is True
        assert len(res.summary_recommendations) > 0

    def test_audit_resource_with_desktop_html(self):
        """Should evaluate composite score taking into account desktop parity."""
        engine = MobileParityEngine()
        req = MobileAuditRequest(
            html=NON_COMPLIANT_MOBILE_HTML,
            desktop_html=DESKTOP_HTML,
            url="https://example.com/page",
        )
        res = engine.audit_resource(req)
        assert res.parity is not None
        assert res.composite_score < 70.0
        assert res.mobile_ready is False
        assert len(res.all_issues) > 5

    def test_generate_fixes_all_enabled(self):
        """Should generate viewport tag, touch target CSS, table wrapper CSS, and fluid media CSS."""
        req = MobileFixRequest(
            include_viewport=True,
            include_touch_targets=True,
            include_responsive_tables=True,
            include_responsive_media=True,
        )
        res = MobileParityEngine.generate_fixes(req)
        assert '<meta name="viewport"' in res.viewport_html_tag
        assert "min-width: 48px;" in res.css_rules
        assert ".table-responsive" in res.css_rules
        assert "max-width: 100%;" in res.css_rules
        assert "table-responsive" in res.html_wrapper_example
        assert "touch-target" in res.html_wrapper_example

    def test_generate_fixes_selective_flags(self):
        """Should omit sections when requested flags are set to False."""
        req = MobileFixRequest(
            include_viewport=True,
            include_touch_targets=False,
            include_responsive_tables=False,
            include_responsive_media=False,
        )
        res = MobileParityEngine.generate_fixes(req)
        assert '<meta name="viewport"' in res.viewport_html_tag
        assert "min-width: 48px;" not in res.css_rules
        assert ".table-responsive" not in res.css_rules

    def test_get_standards(self):
        """Should return authoritative standards catalog with WCAG and Google guidelines."""
        standards = MobileParityEngine.get_standards()
        assert "width=device-width" in standards.viewport_standards["canonical_tag"]
        assert "48x48 CSS pixels" in standards.touch_target_benchmarks["minimum_target_size"]
        assert len(standards.parity_checklist) >= 5
        assert len(standards.anti_patterns_guide) >= 4

    def test_classmethod_entry_points(self):
        """Should invoke classmethods audit and audit_parity_endpoint seamlessly."""
        audit_req = MobileAuditRequest(html=COMPLIANT_HTML)
        audit_res = MobileParityEngine.audit(audit_req)
        assert isinstance(audit_res, MobileAuditResponse)
        assert audit_res.mobile_ready is True

        parity_req = MobileParityRequest(
            desktop_html=DESKTOP_HTML,
            mobile_html=COMPLIANT_HTML,
            url="https://example.com/audit",
        )
        parity_res = MobileParityEngine.audit_parity_endpoint(parity_req)
        assert isinstance(parity_res, MobileParityResponse)
        assert parity_res.url == "https://example.com/audit"
        assert parity_res.parity.parity_score > 0.0


# =====================================================================
# API Route Integration Tests
# =====================================================================

class TestMobileRoutes:
    """Integration tests for FastAPI endpoints mounted under /api/v1/mobile."""

    def test_route_audit_success_single(self):
        """POST /api/v1/mobile/audit with single mobile HTML."""
        payload = {"html": COMPLIANT_HTML, "url": "https://example.com/test"}
        response = client.post("/api/v1/mobile/audit", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["url"] == "https://example.com/test"
        assert data["composite_score"] >= 80.0
        assert data["mobile_ready"] is True
        assert data["usability"]["viewport"]["is_compliant"] is True

    def test_route_audit_success_dual(self):
        """POST /api/v1/mobile/audit with desktop comparison."""
        payload = {
            "html": NON_COMPLIANT_MOBILE_HTML,
            "desktop_html": DESKTOP_HTML,
            "url": "https://example.com/dual",
        }
        response = client.post("/api/v1/mobile/audit", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["parity"] is not None
        assert data["mobile_ready"] is False
        assert len(data["all_issues"]) > 0

    def test_route_audit_empty_html_bad_request(self):
        """POST /api/v1/mobile/audit with whitespace should return 400 Bad Request."""
        payload = {"html": "   "}
        response = client.post("/api/v1/mobile/audit", json=payload)
        assert response.status_code == 400
        assert "HTML content cannot be empty" in response.json()["detail"]

    def test_route_audit_internal_server_error(self):
        """POST /api/v1/mobile/audit should handle unexpected exceptions with 500."""
        with patch("src.api.routes.mobile.MobileParityEngine.audit", side_effect=RuntimeError("Engine crash")):
            response = client.post("/api/v1/mobile/audit", json={"html": "<p>Test</p>"})
            assert response.status_code == 500
            assert "Failed to audit mobile page" in response.json()["detail"]

    def test_route_audit_parity_success(self):
        """POST /api/v1/mobile/audit-parity with valid desktop and mobile HTML."""
        payload = {
            "desktop_html": DESKTOP_HTML,
            "mobile_html": COMPLIANT_HTML,
            "url": "https://example.com/parity-test",
        }
        response = client.post("/api/v1/mobile/audit-parity", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["url"] == "https://example.com/parity-test"
        assert "parity" in data
        assert "metadata_parity" in data["parity"]
        assert isinstance(data["recommendations"], list)

    def test_route_audit_parity_identical_pages_success(self):
        """POST /api/v1/mobile/audit-parity with identical HTML verifies 100% parity."""
        payload = {
            "desktop_html": COMPLIANT_HTML,
            "mobile_html": COMPLIANT_HTML,
            "url": "https://example.com/identical",
        }
        response = client.post("/api/v1/mobile/audit-parity", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["parity"]["parity_score"] == 100.0
        assert any("excellent" in rec.lower() for rec in data["recommendations"])

    def test_route_audit_parity_validation_error(self):
        """POST /api/v1/mobile/audit-parity with invalid whitespace html returns 400."""
        payload = {
            "desktop_html": "   ",
            "mobile_html": COMPLIANT_HTML,
            "url": "https://example.com/parity-test",
        }
        response = client.post("/api/v1/mobile/audit-parity", json=payload)
        assert response.status_code == 400
        assert "Both desktop_html and mobile_html must be non-empty" in response.json()["detail"]

    def test_route_audit_parity_internal_server_error(self):
        """POST /api/v1/mobile/audit-parity handles unexpected exceptions with 500."""
        with patch("src.api.routes.mobile.MobileParityEngine.audit_parity_endpoint", side_effect=Exception("Database failure")):
            response = client.post(
                "/api/v1/mobile/audit-parity",
                json={"desktop_html": "<b>Desktop</b>", "mobile_html": "<b>Mobile</b>"},
            )
            assert response.status_code == 500
            assert "Failed to audit viewport parity" in response.json()["detail"]

    def test_route_generate_fixes_success(self):
        """POST /api/v1/mobile/generate-fixes should return CSS and HTML snippets."""
        payload = {
            "include_viewport": True,
            "include_touch_targets": True,
            "include_responsive_tables": True,
            "include_responsive_media": True,
        }
        response = client.post("/api/v1/mobile/generate-fixes", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "<meta name=\"viewport\"" in data["viewport_html_tag"]
        assert "min-width: 48px;" in data["css_rules"]
        assert "table-responsive" in data["html_wrapper_example"]

    def test_route_generate_fixes_internal_error(self):
        """POST /api/v1/mobile/generate-fixes handles 500 error."""
        with patch("src.api.routes.mobile.MobileParityEngine.generate_fixes", side_effect=Exception("Fix generator error")):
            response = client.post("/api/v1/mobile/generate-fixes", json={})
            assert response.status_code == 500
            assert "Failed to generate mobile fixes" in response.json()["detail"]

    def test_route_standards_success(self):
        """GET /api/v1/mobile/standards should return reference catalog."""
        response = client.get("/api/v1/mobile/standards")
        assert response.status_code == 200
        data = response.json()
        assert "viewport_standards" in data
        assert "touch_target_benchmarks" in data
        assert "parity_checklist" in data
        assert "anti_patterns_guide" in data

    def test_route_standards_internal_error(self):
        """GET /api/v1/mobile/standards handles 500 error."""
        with patch("src.api.routes.mobile.MobileParityEngine.get_standards", side_effect=Exception("Catalog error")):
            response = client.get("/api/v1/mobile/standards")
            assert response.status_code == 500
            assert "Failed to retrieve mobile standards" in response.json()["detail"]
