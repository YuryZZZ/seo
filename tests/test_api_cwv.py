"""
Unit and Integration Tests for Core Web Vitals (CWV) & Real-User Experience (CrUX) Diagnostic Engine (TASK-088).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.cwv_engine import CWVEngine
from src.api.main import app
from src.api.schemas import (
    CWVAssessmentResult,
    CWVBottleneckCategory,
    CWVDiagnosticRequest,
    CWVMetricRating,
)

client = TestClient(app)


# ==============================================================================
# 1. Unit Tests for CWVEngine
# ==============================================================================

class TestCWVEngineUnit:
    """Unit test suite for CWVEngine rating, scoring, and static analysis."""

    def test_rate_metric_lcp_thresholds(self):
        """Test LCP rating and score boundaries (good <= 2500, poor > 4000)."""
        # Good
        rating, score = CWVEngine.rate_metric("LCP", 1800.0)
        assert rating == CWVMetricRating.GOOD
        assert 90.0 <= score <= 100.0

        # Needs Improvement
        rating, score = CWVEngine.rate_metric("LCP", 3200.0)
        assert rating == CWVMetricRating.NEEDS_IMPROVEMENT
        assert 50.0 <= score <= 90.0

        # Poor
        rating, score = CWVEngine.rate_metric("LCP", 5500.0)
        assert rating == CWVMetricRating.POOR
        assert 0.0 <= score <= 50.0

    def test_rate_metric_inp_thresholds(self):
        """Test INP rating boundaries (good <= 200, poor > 500)."""
        rating_good, score_good = CWVEngine.rate_metric("INP", 120.0)
        assert rating_good == CWVMetricRating.GOOD
        assert score_good > 90.0

        rating_med, score_med = CWVEngine.rate_metric("INP", 350.0)
        assert rating_med == CWVMetricRating.NEEDS_IMPROVEMENT
        assert 50.0 <= score_med <= 90.0

        rating_poor, score_poor = CWVEngine.rate_metric("INP", 750.0)
        assert rating_poor == CWVMetricRating.POOR
        assert score_poor < 50.0

    def test_rate_metric_cls_thresholds(self):
        """Test CLS rating boundaries (good <= 0.10, poor > 0.25)."""
        rating_good, _ = CWVEngine.rate_metric("CLS", 0.04)
        assert rating_good == CWVMetricRating.GOOD

        rating_med, _ = CWVEngine.rate_metric("CLS", 0.16)
        assert rating_med == CWVMetricRating.NEEDS_IMPROVEMENT

        rating_poor, _ = CWVEngine.rate_metric("CLS", 0.42)
        assert rating_poor == CWVMetricRating.POOR

    def test_rate_metric_fcp_and_ttfb_thresholds(self):
        """Test FCP and TTFB rating boundaries."""
        # FCP (good <= 1800, poor > 3000)
        r_fcp_good, _ = CWVEngine.rate_metric("FCP", 1400.0)
        assert r_fcp_good == CWVMetricRating.GOOD
        r_fcp_poor, _ = CWVEngine.rate_metric("FCP", 3800.0)
        assert r_fcp_poor == CWVMetricRating.POOR

        # TTFB (good <= 800, poor > 1800)
        r_ttfb_good, _ = CWVEngine.rate_metric("TTFB", 350.0)
        assert r_ttfb_good == CWVMetricRating.GOOD
        r_ttfb_med, _ = CWVEngine.rate_metric("TTFB", 1200.0)
        assert r_ttfb_med == CWVMetricRating.NEEDS_IMPROVEMENT
        r_ttfb_poor, _ = CWVEngine.rate_metric("TTFB", 2400.0)
        assert r_ttfb_poor == CWVMetricRating.POOR

    def test_rate_metric_unknown(self):
        """Test rating of unrecognized metric key returns fallback."""
        rating, score = CWVEngine.rate_metric("UNKNOWN_METRIC", 100.0)
        assert rating == CWVMetricRating.NEEDS_IMPROVEMENT
        assert score == 50.0

    def test_diagnose_perfect_pass(self):
        """Test assessment PASS when all Core Web Vitals are GOOD."""
        req = CWVDiagnosticRequest(
            url="https://example.com/fast-page",
            lcp_ms=1800.0,
            inp_ms=120.0,
            cls=0.03,
            fcp_ms=1100.0,
            ttfb_ms=300.0,
        )
        res = CWVEngine.diagnose(req)

        assert res.url == "https://example.com/fast-page"
        assert res.assessment == CWVAssessmentResult.PASS
        assert res.overall_cwv_score >= 90.0
        assert len(res.metrics) == 5
        assert len(res.bottlenecks) == 0
        assert any("pass CrUX standards" in r for r in res.recommendations)

    def test_diagnose_fail_single_core_metric(self):
        """Test assessment FAIL if even a single core metric (e.g. INP) is not GOOD."""
        req = CWVDiagnosticRequest(
            url="https://example.com/sluggish-inp",
            lcp_ms=1900.0,  # Good
            inp_ms=320.0,   # Needs Improvement
            cls=0.04,       # Good
        )
        res = CWVEngine.diagnose(req)

        assert res.assessment == CWVAssessmentResult.FAIL
        assert any(b.category == CWVBottleneckCategory.INP_MAIN_THREAD for b in res.bottlenecks)
        assert any("Reduce INP" in r for r in res.recommendations)

    def test_diagnose_html_image_cls_and_scripts(self):
        """Test static HTML inspection catches missing image dimensions and blocking scripts."""
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Test Page</title>
            <script src="/legacy-tracker.js"></script>
        </head>
        <body>
            <img src="/banner.png" alt="Banner">
            <img src="/photo.jpg" width="800" height="600" alt="Sized photo">
        </body>
        </html>
        """
        req = CWVDiagnosticRequest(
            url="https://example.com/unoptimized-html",
            lcp_ms=2200.0,
            inp_ms=140.0,
            cls=0.02,
            html_content=html,
        )
        res = CWVEngine.diagnose(req)

        categories = [b.category for b in res.bottlenecks]
        assert CWVBottleneckCategory.CLS_LAYOUT_STABILITY in categories
        assert CWVBottleneckCategory.RENDER_BLOCKING_RESOURCES in categories
        assert CWVBottleneckCategory.LCP_RESOURCE_LOADING in categories

        # Check remediation snippet contains guidance
        cls_b = next(b for b in res.bottlenecks if b.category == CWVBottleneckCategory.CLS_LAYOUT_STABILITY)
        assert "width and height" in cls_b.remediation_snippet

    def test_diagnose_html_excessive_dom_size(self):
        """Test detection of excessive DOM tree size (>1500 elements)."""
        # Generate HTML with 1600 div elements
        repeated_tags = "<div><span>Item</span></div>" * 850
        html = f"<html><head><title>Bloated DOM</title></head><body>{repeated_tags}</body></html>"

        req = CWVDiagnosticRequest(
            url="https://example.com/bloated-dom",
            lcp_ms=2100.0,
            inp_ms=180.0,
            cls=0.05,
            html_content=html,
        )
        res = CWVEngine.diagnose(req)

        dom_bottlenecks = [b for b in res.bottlenecks if b.category == CWVBottleneckCategory.DOM_SIZE]
        assert len(dom_bottlenecks) == 1
        assert "Excessive DOM tree size" in dom_bottlenecks[0].title
        assert any("Flatten DOM tree" in r for r in res.recommendations)

    def test_diagnose_elevated_ttfb_and_fcp(self):
        """Test diagnostics and bottlenecks for high TTFB and FCP."""
        req = CWVDiagnosticRequest(
            url="https://example.com/slow-origin",
            lcp_ms=3600.0,
            inp_ms=220.0,
            cls=0.18,
            fcp_ms=3200.0,
            ttfb_ms=2100.0,
        )
        res = CWVEngine.diagnose(req)

        assert res.assessment == CWVAssessmentResult.FAIL
        ttfb_b = next(b for b in res.bottlenecks if b.category == CWVBottleneckCategory.SERVER_LATENCY)
        assert "Slow Server Response Time" in ttfb_b.title
        assert "Cache-Control" in ttfb_b.remediation_snippet
        assert any("Improve FCP" in r for r in res.recommendations)

    def test_diagnose_empty_input(self):
        """Test diagnose with no metrics provided."""
        req = CWVDiagnosticRequest(url="https://example.com/empty")
        res = CWVEngine.diagnose(req)

        assert res.overall_cwv_score == 0.0
        assert res.assessment == CWVAssessmentResult.FAIL
        assert len(res.metrics) == 0

    def test_get_thresholds(self):
        """Test retrieval of CrUX official thresholds and assessment criteria."""
        resp = CWVEngine.get_thresholds()
        assert "LCP" in resp.thresholds
        assert "INP" in resp.thresholds
        assert "CLS" in resp.thresholds
        assert "FCP" in resp.thresholds
        assert "TTFB" in resp.thresholds
        assert resp.thresholds["LCP"]["good"] == 2500.0
        assert resp.thresholds["INP"]["good"] == 200.0
        assert resp.thresholds["CLS"]["good"] == 0.10
        assert "weights" in resp.model_dump()
        assert "Google Page Experience requires" in resp.assessment_rule


# ==============================================================================
# 2. REST API Integration Tests
# ==============================================================================

class TestCWVApiIntegration:
    """REST API endpoint test suite for /api/v1/cwv."""

    def test_get_thresholds_endpoint(self):
        """Test GET /api/v1/cwv/thresholds returns 200 and schema data."""
        response = client.get("/api/v1/cwv/thresholds")
        assert response.status_code == 200
        data = response.json()
        assert "thresholds" in data
        assert "assessment_rule" in data
        assert "weights" in data
        assert data["weights"]["LCP"] == 0.25
        assert data["weights"]["INP"] == 0.25
        assert data["weights"]["CLS"] == 0.25

    def test_post_diagnose_pass(self):
        """Test POST /api/v1/cwv/diagnose returns 200 OK with PASS assessment."""
        payload = {
            "url": "https://example.com/top-performance",
            "lcp_ms": 1950.0,
            "inp_ms": 110.0,
            "cls": 0.02,
            "fcp_ms": 900.0,
            "ttfb_ms": 280.0,
        }
        response = client.post("/api/v1/cwv/diagnose", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["assessment"] == "pass"
        assert data["overall_cwv_score"] >= 90.0
        assert len(data["metrics"]) == 5
        assert len(data["bottlenecks"]) == 0

    def test_post_diagnose_fail_with_html_remediations(self):
        """Test POST /api/v1/cwv/diagnose returns 200 OK with FAIL and actionable fixes."""
        payload = {
            "url": "https://example.com/needs-work",
            "lcp_ms": 4200.0,
            "inp_ms": 450.0,
            "cls": 0.28,
            "html_content": (
                "<html><head><script src='/sync.js'></script></head>"
                "<body><img src='/test.png'></body></html>"
            ),
        }
        response = client.post("/api/v1/cwv/diagnose", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["assessment"] == "fail"
        assert len(data["bottlenecks"]) >= 3
        assert any(b["category"] == "cls_layout_stability" for b in data["bottlenecks"])
        assert any(b["category"] == "render_blocking_resources" for b in data["bottlenecks"])

    def test_post_diagnose_negative_invalid_input(self):
        """Test POST /api/v1/cwv/diagnose with negative metric value returns 422."""
        payload = {
            "url": "https://example.com",
            "lcp_ms": -500.0,  # Negative value violates ge=0.0 constraint
        }
        response = client.post("/api/v1/cwv/diagnose", json=payload)
        assert response.status_code == 422

    def test_post_diagnose_internal_server_error_handling(self):
        """Test POST /api/v1/cwv/diagnose gracefully handles exceptions with 500."""
        with patch.object(CWVEngine, "diagnose", side_effect=RuntimeError("Simulated engine crash")):
            payload = {"url": "https://example.com/crash"}
            response = client.post("/api/v1/cwv/diagnose", json=payload)
            assert response.status_code == 500
            data = response.json()
            assert "Failed to diagnose Core Web Vitals" in data["detail"]

    def test_get_thresholds_internal_server_error_handling(self):
        """Test GET /api/v1/cwv/thresholds gracefully handles exceptions with 500."""
        with patch.object(CWVEngine, "get_thresholds", side_effect=RuntimeError("Simulated metadata crash")):
            response = client.get("/api/v1/cwv/thresholds")
            assert response.status_code == 500
            data = response.json()
            assert "Failed to retrieve CWV thresholds" in data["detail"]
