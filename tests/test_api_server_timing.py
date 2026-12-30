"""Unit and integration tests for Server-Timing, HTTP 103 Early Hints & Resource Hints Engine (TASK-106).

Covers:
- W3C Server-Timing header parsing, category mapping, and TTFB attribution.
- Resource Hint HTML & Link header parsing.
- Anti-pattern detection (missing 'as', missing 'crossorigin' on fonts, excessive preconnects,
  redundant dns-prefetch, preload/prefetch collision).
- Critical Request Chain depth and weight traversal.
- RFC 8297 Early Hints header and multi-platform server configuration generation.
- Authoritative standards catalog.
- FastAPI endpoint responses, 400 validation, 422 schema errors, and 500 exception handling.
"""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes import include_routers
from src.api.schemas import (
    CriticalRequestNode,
    EarlyHintsGenerationRequest,
    ResourceHintAuditRequest,
    ResourceHintItem,
    ResourceHintType,
    ServerTimingAuditRequest,
)
from src.api.server_timing_engine import ServerTimingEngine


@pytest.fixture
def app():
    app_instance = FastAPI(title="Test App - Server Timing Engine")
    include_routers(app_instance)
    return app_instance


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def engine():
    return ServerTimingEngine()


# ============================================================================
# 1. TestServerTimingParsing
# ============================================================================

class TestServerTimingParsing:
    """Tests for W3C Server-Timing header parsing."""

    def test_parse_valid_header(self, engine):
        header = 'db;dur=53.2;desc="PostgreSQL query", cache;dur=4.1;desc="Redis HIT"'
        metrics = engine.parse_server_timing(header)

        assert len(metrics) == 2
        assert metrics[0].name == "db"
        assert metrics[0].duration_ms == 53.2
        assert metrics[0].description == "PostgreSQL query"
        assert metrics[0].category == "database"

        assert metrics[1].name == "cache"
        assert metrics[1].duration_ms == 4.1
        assert metrics[1].description == "Redis HIT"
        assert metrics[1].category == "caching"

    def test_parse_parameter_without_duration(self, engine):
        header = 'cache;desc="HIT", auth;dur=12.0'
        metrics = engine.parse_server_timing(header)

        assert len(metrics) == 2
        assert metrics[0].name == "cache"
        assert metrics[0].duration_ms is None
        assert metrics[0].description == "HIT"
        assert metrics[0].category == "caching"

        assert metrics[1].name == "auth"
        assert metrics[1].duration_ms == 12.0
        assert metrics[1].category == "authentication"

    def test_parse_empty_or_whitespace(self, engine):
        assert engine.parse_server_timing("") == []
        assert engine.parse_server_timing("   ") == []

    def test_parse_quoted_commas(self, engine):
        header = 'ssr;dur=85.0;desc="SSR, React component", cdn;desc="Fastly, HIT"'
        metrics = engine.parse_server_timing(header)

        assert len(metrics) == 2
        assert metrics[0].name == "ssr"
        assert metrics[0].duration_ms == 85.0
        assert metrics[0].description == "SSR, React component"
        assert metrics[0].category == "rendering"

        assert metrics[1].name == "cdn"
        assert metrics[1].description == "Fastly, HIT"
        assert metrics[1].category == "caching"

    def test_parse_malformed_duration(self, engine):
        header = "api;dur=not_a_number;desc=Gateway"
        metrics = engine.parse_server_timing(header)

        assert len(metrics) == 1
        assert metrics[0].name == "api"
        assert metrics[0].duration_ms is None
        assert metrics[0].category == "upstream_network"


# ============================================================================
# 2. TestServerTimingAuditing
# ============================================================================

class TestServerTimingAuditing:
    """Tests for Server-Timing performance attribution and TTFB correlation."""

    def test_optimal_server_timing(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='cache;dur=5.0;desc="Redis", db;dur=45.0;desc="SQL"',
            ttfb_ms=300.0,
        )
        res = engine.audit_server_timing(req)

        assert res.status == "OPTIMAL"
        assert res.total_server_duration_ms == 50.0
        assert res.dominant_stage == "database"
        assert res.server_to_ttfb_ratio == pytest.approx(0.167, 0.01)
        assert len(res.issues_found) == 0

    def test_acceptable_server_timing(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='db;dur=150.0, render;dur=180.0',
            ttfb_ms=600.0,
        )
        res = engine.audit_server_timing(req)

        assert res.status == "ACCEPTABLE"
        assert res.total_server_duration_ms == 330.0
        assert res.dominant_stage == "rendering"

    def test_slow_degraded_server_timing(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='db;dur=450.0;desc="Slow Postgres", render;dur=200.0',
            ttfb_ms=900.0,
            threshold_slow_server_ms=500.0,
        )
        res = engine.audit_server_timing(req)

        assert res.status == "DEGRADED"
        assert res.total_server_duration_ms == 650.0
        assert any("exceeds the 500.0ms threshold" in issue for issue in res.issues_found)
        assert any("database" in rec.lower() for rec in res.recommendations)

    def test_critical_server_timing(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='db;dur=900.0, render;dur=500.0',
            ttfb_ms=2100.0,
        )
        res = engine.audit_server_timing(req)

        assert res.status == "CRITICAL"
        assert res.total_server_duration_ms == 1400.0
        assert any("primarily server-bound" in issue for issue in res.issues_found)

    def test_elevated_ttfb_network_bound(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='cache;dur=10.0, db;dur=30.0',
            ttfb_ms=1200.0,  # High TTFB but fast server
        )
        res = engine.audit_server_timing(req)

        assert any("network, CDN cache miss" in issue for issue in res.issues_found)
        assert any("Multi-Region CDN" in rec for rec in res.recommendations)

    def test_empty_header_raises_value_error(self, engine):
        req = ServerTimingAuditRequest(server_timing_header="   ")
        with pytest.raises(ValueError, match="Server-Timing header cannot be empty"):
            engine.audit_server_timing(req)

    def test_auth_and_upstream_recommendations(self, engine):
        req = ServerTimingAuditRequest(
            server_timing_header='auth;dur=300.0;desc="Token verify", api;dur=350.0;desc="Upstream"',
        )
        res = engine.audit_server_timing(req)
        assert res.dominant_stage == "upstream_network"
        assert any("upstream" in rec.lower() for rec in res.recommendations)


# ============================================================================
# 3. TestResourceHintParsing
# ============================================================================

class TestResourceHintParsing:
    """Tests for extracting resource hints from HTML and Link headers."""

    def test_parse_html_link_tags(self, engine):
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <link rel="preload" href="/static/css/main.css" as="style">
            <link rel="preload" href="/static/fonts/inter.woff2" as="font" crossorigin>
            <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin="anonymous">
            <link rel="prefetch" href="/article/next-page">
            <link rel="dns-prefetch" href="https://cdn.example.com">
            <link rel="modulepreload" href="/static/js/app.mjs">
        </head>
        <body><h1>Hello</h1></body>
        </html>
        """
        hints = engine.parse_html_resource_hints(html)
        assert len(hints) == 6

        assert hints[0].hint_type == ResourceHintType.PRELOAD
        assert hints[0].as_attribute == "style"
        assert hints[0].url == "/static/css/main.css"

        assert hints[1].hint_type == ResourceHintType.PRELOAD
        assert hints[1].as_attribute == "font"
        assert hints[1].crossorigin == "anonymous"

        assert hints[2].hint_type == ResourceHintType.PRECONNECT
        assert hints[2].crossorigin == "anonymous"

        assert hints[3].hint_type == ResourceHintType.PREFETCH
        assert hints[4].hint_type == ResourceHintType.DNS_PREFETCH
        assert hints[5].hint_type == ResourceHintType.MODULEPRELOAD

    def test_parse_link_headers(self, engine):
        headers = [
            '</style.css>; rel=preload; as=style, <https://fonts.gstatic.com>; rel=preconnect; crossorigin',
            '<https://analytics.google.com>; rel=dns-prefetch',
        ]
        hints = engine.parse_link_headers(headers)
        assert len(hints) == 3

        assert hints[0].url == "/style.css"
        assert hints[0].hint_type == ResourceHintType.PRELOAD
        assert hints[0].as_attribute == "style"

        assert hints[1].url == "https://fonts.gstatic.com"
        assert hints[1].hint_type == ResourceHintType.PRECONNECT
        assert hints[1].crossorigin == "anonymous"

        assert hints[2].url == "https://analytics.google.com"
        assert hints[2].hint_type == ResourceHintType.DNS_PREFETCH

    def test_parse_empty_content(self, engine):
        assert engine.parse_html_resource_hints("") == []
        assert engine.parse_link_headers([]) == []


# ============================================================================
# 4. TestResourceHintAntiPatterns
# ============================================================================

class TestResourceHintAntiPatterns:
    """Tests for detecting resource hint anti-patterns and computing health score."""

    def test_missing_as_attribute(self, engine):
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(
                    url="/static/bundle.js",
                    hint_type=ResourceHintType.PRELOAD,
                    as_attribute=None,
                )
            ]
        )
        res = engine.audit_resource_hints(req)

        assert "MISSING_AS_ATTRIBUTE" in res.anti_patterns_detected
        assert res.health_score == 85.0  # 100 - 15
        assert res.health_status == "OPTIMAL"
        assert any("'as' attribute" in rec.lower() or "preload tags" in rec.lower() for rec in res.recommendations)

    def test_font_preload_missing_crossorigin(self, engine):
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(
                    url="/fonts/roboto.woff2",
                    hint_type=ResourceHintType.PRELOAD,
                    as_attribute="font",
                    crossorigin=None,
                )
            ]
        )
        res = engine.audit_resource_hints(req)

        assert "FONT_PRELOAD_MISSING_CROSSORIGIN" in res.anti_patterns_detected
        assert res.health_score == 80.0  # 100 - 20
        assert res.health_status == "ACCEPTABLE"
        assert any("crossorigin" in rec.lower() for rec in res.recommendations)

    def test_excessive_preconnect(self, engine):
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(url="https://api1.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://api2.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://api3.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://api4.com", hint_type=ResourceHintType.PRECONNECT),
            ]
        )
        res = engine.audit_resource_hints(req)

        assert "EXCESSIVE_PRECONNECT" in res.anti_patterns_detected
        assert len(res.preconnect_origins) == 4
        assert any("limit preconnect" in rec.lower() for rec in res.recommendations)

    def test_redundant_dns_prefetch(self, engine):
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(url="https://fonts.gstatic.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://fonts.gstatic.com", hint_type=ResourceHintType.DNS_PREFETCH),
            ]
        )
        res = engine.audit_resource_hints(req)

        assert "REDUNDANT_DNS_PREFETCH" in res.anti_patterns_detected
        assert any("redundant" in rec.lower() for rec in res.recommendations)

    def test_preload_prefetch_collision(self, engine):
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(url="/static/data.json", hint_type=ResourceHintType.PRELOAD, as_attribute="fetch"),
                ResourceHintItem(url="/static/data.json", hint_type=ResourceHintType.PREFETCH),
            ]
        )
        res = engine.audit_resource_hints(req)

        assert "PRELOAD_AND_PREFETCH_COLLISION" in res.anti_patterns_detected
        assert any("collision" in rec.lower() for rec in res.recommendations)

    def test_critical_degraded_composite_score(self, engine):
        # Trigger all anti-patterns
        req = ResourceHintAuditRequest(
            hints=[
                ResourceHintItem(url="/fonts/test.woff2", hint_type=ResourceHintType.PRELOAD, as_attribute="font", crossorigin=None),
                ResourceHintItem(url="/scripts/bundle.js", hint_type=ResourceHintType.PRELOAD, as_attribute=None),
                ResourceHintItem(url="https://origin1.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://origin2.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://origin3.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://origin4.com", hint_type=ResourceHintType.PRECONNECT),
                ResourceHintItem(url="https://origin1.com", hint_type=ResourceHintType.DNS_PREFETCH),
                ResourceHintItem(url="/collision.js", hint_type=ResourceHintType.PRELOAD, as_attribute="script"),
                ResourceHintItem(url="/collision.js", hint_type=ResourceHintType.PREFETCH),
            ]
        )
        res = engine.audit_resource_hints(req)

        # Penalties: -20 (font), -15 (as), -15 (excessive preconnect), -10 (dns), -10 (collision) = 30.0 score
        assert res.health_score <= 40.0
        assert res.health_status == "CRITICAL"


# ============================================================================
# 5. TestCriticalRequestChain
# ============================================================================

class TestCriticalRequestChain:
    """Tests for traversing Critical Request Chains and evaluating depth/weight."""

    def test_shallow_critical_chain(self, engine):
        chain = [
            CriticalRequestNode(
                url="/index.html",
                resource_type="document",
                depth=1,
                duration_ms=40.0,
                transfer_size_kb=15.0,
                children=[
                    {
                        "url": "/static/css/style.css",
                        "resource_type": "style",
                        "depth": 2,
                        "duration_ms": 30.0,
                        "transfer_size_kb": 25.0,
                    }
                ],
            )
        ]
        req = ResourceHintAuditRequest(
            html_content='<link rel="preload" href="/static/css/style.css" as="style">',
            critical_chain=chain,
        )
        res = engine.audit_resource_hints(req)

        assert res.critical_chain_depth == 2
        assert res.critical_chain_transfer_kb == 40.0
        assert res.critical_chain_estimated_latency_ms == 70.0
        assert res.health_score == 100.0

    def test_deep_critical_chain_penalty(self, engine):
        chain = [
            CriticalRequestNode(
                url="/index.html",
                resource_type="document",
                depth=1,
                duration_ms=40.0,
                transfer_size_kb=20.0,
                children=[
                    {
                        "url": "/style.css",
                        "depth": 2,
                        "duration_ms": 30.0,
                        "transfer_size_kb": 50.0,
                        "children": [
                            {
                                "url": "/imported.css",
                                "depth": 3,
                                "duration_ms": 35.0,
                                "transfer_size_kb": 60.0,
                                "children": [
                                    {
                                        "url": "/font.woff2",
                                        "depth": 4,
                                        "duration_ms": 50.0,
                                        "transfer_size_kb": 80.0,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            )
        ]
        req = ResourceHintAuditRequest(critical_chain=chain)
        res = engine.audit_resource_hints(req)

        assert res.critical_chain_depth == 4
        assert res.critical_chain_transfer_kb == 210.0  # > 150KB
        # Penalties: -10 (depth > 2), -10 (transfer > 150KB)
        assert res.health_score == 80.0
        assert res.health_status == "ACCEPTABLE"
        assert any("depth is 4" in rec.lower() for rec in res.recommendations)
        assert any("transfer size" in rec.lower() for rec in res.recommendations)


# ============================================================================
# 6. TestEarlyHintsGeneration
# ============================================================================

class TestEarlyHintsGeneration:
    """Tests for synthesizing RFC 8297 Early Hints and server configurations."""

    def test_generate_early_hints_full(self, engine):
        req = EarlyHintsGenerationRequest(
            preload_styles=["/static/css/app.css"],
            preload_fonts=["/static/fonts/inter.woff2"],
            preload_scripts=["/static/js/vendor.mjs", "/static/js/legacy.js"],
            preconnect_origins=["https://fonts.gstatic.com/"],
            prefetch_urls=["/next-page.html"],
        )
        res = engine.generate_early_hints(req)

        assert "</static/css/app.css>; rel=preload; as=style" in res.rfc8297_link_header
        assert "</static/fonts/inter.woff2>; rel=preload; as=font; crossorigin" in res.rfc8297_link_header
        assert "</static/js/vendor.mjs>; rel=modulepreload" in res.rfc8297_link_header
        assert "</static/js/legacy.js>; rel=preload; as=script" in res.rfc8297_link_header
        assert "<https://fonts.gstatic.com>; rel=preconnect; crossorigin" in res.rfc8297_link_header
        assert "</next-page.html>; rel=prefetch" in res.rfc8297_link_header

        # HTML elements
        assert any('rel="modulepreload"' in tag for tag in res.link_elements_html)
        assert any('rel="preconnect"' in tag for tag in res.link_elements_html)

        # Server configs
        assert "status: 103" in res.cloudflare_workers_snippet
        assert "early_hints on;" in res.nginx_conf_snippet
        assert "Header add Link" in res.apache_htaccess_snippet
        assert "next.config.js" in res.nextjs_headers_snippet

    def test_get_standards(self, engine):
        catalog = engine.get_standards()
        assert "Server-Timing" in catalog.w3c_server_timing_spec["header_name"]
        assert catalog.rfc8297_early_hints_spec["status_code"] == 103
        assert catalog.ttfb_thresholds_ms["good"] == 800.0
        assert len(catalog.best_practices) >= 4


# ============================================================================
# 7. TestApiEndpoints
# ============================================================================

class TestApiEndpoints:
    """Integration tests for FastAPI /api/v1/server-timing endpoints."""

    def test_audit_timing_endpoint_200(self, client):
        payload = {
            "server_timing_header": 'db;dur=45.2;desc="MySQL", cache;dur=2.0;desc="Redis"',
            "ttfb_ms": 320.0,
            "threshold_slow_server_ms": 500.0,
        }
        resp = client.post("/api/v1/server-timing/audit-timing", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "OPTIMAL"
        assert data["total_server_duration_ms"] == 47.2
        assert data["dominant_stage"] == "database"
        assert len(data["metrics"]) == 2

    def test_audit_timing_endpoint_400_empty(self, client):
        payload = {
            "server_timing_header": "   ",
        }
        resp = client.post("/api/v1/server-timing/audit-timing", json=payload)
        assert resp.status_code == 400
        assert "Server-Timing header cannot be empty" in resp.json()["detail"]

    def test_audit_timing_endpoint_422_missing_field(self, client):
        resp = client.post("/api/v1/server-timing/audit-timing", json={})
        assert resp.status_code == 422

    def test_audit_hints_endpoint_200(self, client):
        payload = {
            "html_content": '<link rel="preload" href="/font.woff2" as="font">',
        }
        resp = client.post("/api/v1/server-timing/audit-hints", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_hints_found"] == 1
        assert "FONT_PRELOAD_MISSING_CROSSORIGIN" in data["anti_patterns_detected"]
        assert data["health_score"] == 80.0

    def test_audit_hints_endpoint_400_empty(self, client):
        payload = {
            "html_content": "",
            "link_headers": [],
            "hints": [],
        }
        resp = client.post("/api/v1/server-timing/audit-hints", json=payload)
        assert resp.status_code == 400
        assert "At least one of" in resp.json()["detail"]

    def test_generate_early_hints_endpoint_200(self, client):
        payload = {
            "preload_styles": ["/style.css"],
            "preconnect_origins": ["https://cdn.example.com"],
        }
        resp = client.post("/api/v1/server-timing/generate-early-hints", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert "</style.css>; rel=preload; as=style" in data["rfc8297_link_header"]
        assert "early_hints on;" in data["nginx_conf_snippet"]

    def test_generate_early_hints_endpoint_400_no_items(self, client):
        payload = {
            "preload_styles": [],
            "preload_fonts": [],
            "preload_scripts": [],
            "preconnect_origins": [],
            "prefetch_urls": [],
        }
        resp = client.post("/api/v1/server-timing/generate-early-hints", json=payload)
        assert resp.status_code == 400
        assert "At least one resource" in resp.json()["detail"]

    def test_get_catalog_endpoint_200(self, client):
        resp = client.get("/api/v1/server-timing/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert data["rfc8297_early_hints_spec"]["status_code"] == 103
        assert "Server-Timing" in data["w3c_server_timing_spec"]["header_name"]

    def test_audit_timing_500_internal_error(self, client):
        with patch.object(ServerTimingEngine, "audit_server_timing", side_effect=RuntimeError("Mock internal crash")):
            resp = client.post(
                "/api/v1/server-timing/audit-timing",
                json={"server_timing_header": "db;dur=50"},
            )
            assert resp.status_code == 500
            assert resp.json()["detail"] == "Internal error processing Server-Timing audit."
            assert "Mock internal crash" not in resp.text

    def test_audit_hints_500_internal_error(self, client):
        with patch.object(ServerTimingEngine, "audit_resource_hints", side_effect=RuntimeError("Mock hints crash")):
            resp = client.post(
                "/api/v1/server-timing/audit-hints",
                json={"html_content": "<link rel='preload' href='/test.css' as='style'>"},
            )
            assert resp.status_code == 500
            assert resp.json()["detail"] == "Internal error processing resource hints audit."
            assert "Mock hints crash" not in resp.text

    def test_generate_early_hints_500_internal_error(self, client):
        with patch.object(ServerTimingEngine, "generate_early_hints", side_effect=RuntimeError("Mock early hints crash")):
            resp = client.post(
                "/api/v1/server-timing/generate-early-hints",
                json={"preload_styles": ["/style.css"]},
            )
            assert resp.status_code == 500
            assert resp.json()["detail"] == "Internal error generating Early Hints."
            assert "Mock early hints crash" not in resp.text

    def test_get_catalog_500_internal_error(self, client):
        with patch.object(ServerTimingEngine, "get_standards", side_effect=RuntimeError("Mock catalog crash")):
            resp = client.get("/api/v1/server-timing/catalog")
            assert resp.status_code == 500
            assert resp.json()["detail"] == "Failed to retrieve standards catalog."
            assert "Mock catalog crash" not in resp.text
