"""Tests for JavaScript Rendering Budget, Dynamic Hydration & DOM Depth Optimization Engine (TASK-100)."""

from __future__ import annotations

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.dom_rendering_engine import DomRenderingEngine
from src.api.main import app
from src.api.schemas import (
    DomComplexityRequest,
    DomComplexityResponse,
    DomComplexityRiskBand,
    DomOptimizationCatalogResponse,
    HydrationBudgetRequest,
    HydrationBudgetResponse,
    ScriptAuditItem,
    ScriptExecutionType,
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# =============================================================================
# Unit Tests: DOM Complexity & Depth Engine
# =============================================================================


class TestDomComplexityEngine:
    def test_audit_dom_empty_inputs(self):
        """Empty URL or HTML should raise ValueError."""
        with pytest.raises(ValueError, match="URL cannot be empty"):
            DomRenderingEngine.audit_dom(DomComplexityRequest(url="", html="<p>Test</p>"))

        with pytest.raises(ValueError, match="HTML document content cannot be empty"):
            DomRenderingEngine.audit_dom(DomComplexityRequest(url="https://example.com", html="   "))

    def test_audit_dom_shallow_safe(self):
        """Shallow, clean DOM should have safe risk band and low WRS timeout risk."""
        html = """
        <!DOCTYPE html>
        <html lang="en">
          <head><title>Clean Page</title></head>
          <body>
            <header><h1>Welcome</h1></header>
            <main>
              <article>
                <p>Hello world paragraph.</p>
              </article>
            </main>
          </body>
        </html>
        """
        request = DomComplexityRequest(url="https://example.com/clean", html=html)
        result = DomRenderingEngine.audit_dom(request)

        assert isinstance(result, DomComplexityResponse)
        assert result.max_depth <= 6
        assert result.total_nodes < 20
        assert result.risk_band == DomComplexityRiskBand.SAFE
        assert result.wrs_timeout_risk <= 20.0
        assert len(result.violations) == 0

    def test_audit_dom_deep_hierarchy_warning_and_critical(self):
        """Nesting beyond 32 triggers Warning; beyond 48 triggers Critical violation."""
        # Build 36-level nested DOM
        nested_html = "<p>Deep Leaf</p>"
        for i in range(36):
            nested_html = f"<div class='level-{i}'>{nested_html}</div>"
        full_html = f"<html><body><div id='app'>{nested_html}</div></body></html>"

        req_warning = DomComplexityRequest(url="https://example.com/deep-warning", html=full_html)
        res_warning = DomRenderingEngine.audit_dom(req_warning)

        assert res_warning.max_depth > 32
        assert any("Warning: Excessive DOM depth" in v for v in res_warning.violations)
        assert any("Flatten nested component trees" in r for r in res_warning.remediations)

        # Build 52-level nested DOM
        critical_nested = "<span id='target'>Ultra Deep</span>"
        for i in range(52):
            critical_nested = f"<div>{critical_nested}</div>"
        crit_html = f"<html><body>{critical_nested}</body></html>"

        req_crit = DomComplexityRequest(url="https://example.com/deep-critical", html=crit_html)
        res_crit = DomRenderingEngine.audit_dom(req_crit)

        assert res_crit.max_depth > 48
        assert any("Critical: Excessive DOM depth" in v for v in res_crit.violations)
        assert res_crit.wrs_timeout_risk > 30.0

    def test_audit_dom_large_node_count(self):
        """Excessive node count triggers warnings (>800) and critical violations (>1400)."""
        # Generate 850 items
        items = "".join([f"<li>Item {i}</li>" for i in range(850)])
        html = f"<html><body><ul>{items}</ul></body></html>"

        req = DomComplexityRequest(url="https://example.com/large", html=html)
        res = DomRenderingEngine.audit_dom(req)

        assert res.total_nodes > 800
        assert any("Excessive DOM size" in v for v in res.violations)
        assert any("content-visibility: auto" in r for r in res.remediations)

        # Generate 1450 items
        large_items = "".join([f"<span>Token {i}</span>" for i in range(1450)])
        html_crit = f"<html><body><div>{large_items}</div></body></html>"

        res_crit = DomRenderingEngine.audit_dom(DomComplexityRequest(url="https://example.com/crit", html=html_crit))
        assert res_crit.total_nodes > 1400
        assert any("Critical: Excessive DOM size" in v for v in res_crit.violations)

    def test_audit_dom_max_fanout(self):
        """Parent with > 60 immediate children triggers fanout warning and virtualization advice."""
        children = "".join([f"<button class='btn'>Action {i}</button>" for i in range(75)])
        html = f"<html><body><div id='action-toolbar'>{children}</div></body></html>"

        req = DomComplexityRequest(url="https://example.com/fanout", html=html)
        res = DomRenderingEngine.audit_dom(req)

        assert res.max_fanout == 75
        assert res.max_fanout_parent_tag == "div"
        assert any("Excessive parent fanout" in v for v in res.violations)
        assert any("virtualize items" in r for r in res.remediations)

    def test_audit_dom_redundant_containers(self):
        """Chains of single-child non-semantic containers are detected and flagged."""
        redundant_chain = "<div><div><div><div><span>Single Inner</span></div></div></div></div>"
        html = f"<html><body><main>{redundant_chain}</main></body></html>"

        req = DomComplexityRequest(url="https://example.com/wrappers", html=html)
        res = DomRenderingEngine.audit_dom(req)

        assert res.redundant_containers_count >= 3
        assert any("redundant single-child container chains" in v for v in res.violations)
        assert any("Prune superfluous wrapper elements" in r for r in res.remediations)

    def test_audit_dom_critical_composite_risk_band(self):
        """Severe DOM complexity (depth + nodes + fanout + redundant containers) triggers CRITICAL risk band."""
        inner = "".join([f"<p>Leaf {i}</p>" for i in range(100)])
        chain = inner
        for _ in range(48):
            chain = f"<div>{chain}</div>"

        extra_nodes = "".join([f"<span>Extra {i}</span>" for i in range(1200)])
        html = f"<html><body>{chain}<aside>{extra_nodes}</aside></body></html>"

        req = DomComplexityRequest(url="https://example.com/critical-dom", html=html)
        res = DomRenderingEngine.audit_dom(req)

        assert res.risk_band == DomComplexityRiskBand.CRITICAL
        assert res.wrs_timeout_risk > 75.0


    def test_audit_dom_selector_path_and_ids(self):
        """Deepest path accurately captures tag names, classes, and IDs."""
        html = """
        <html>
          <body>
            <div id="main-container">
              <section class="content-block">
                <article>
                  <p id="target-leaf">Deepest Text</p>
                </article>
              </section>
            </div>
          </body>
        </html>
        """
        req = DomComplexityRequest(url="https://example.com/selectors", html=html)
        res = DomRenderingEngine.audit_dom(req)

        assert "div#main-container" in res.deepest_path
        assert "section.content-block" in res.deepest_path
        assert "p#target-leaf" in res.deepest_path

    def test_audit_dom_fragment_without_html_root(self):
        """Handles HTML fragments lacking <html> or <body> gracefully."""
        fragment = "<div class='widget'><p>Widget Paragraph</p></div>"
        req = DomComplexityRequest(url="https://example.com/fragment", html=fragment)
        res = DomRenderingEngine.audit_dom(req)

        assert res.total_nodes >= 2
        assert res.max_depth >= 2


# =============================================================================
# Unit Tests: JavaScript Hydration & Script Budget Engine
# =============================================================================


class TestHydrationBudgetEngine:
    def test_audit_scripts_empty_inputs(self):
        """Empty URL or HTML should raise ValueError."""
        with pytest.raises(ValueError, match="URL cannot be empty"):
            DomRenderingEngine.audit_scripts(HydrationBudgetRequest(url="", html="<p>Test</p>"))

        with pytest.raises(ValueError, match="HTML document content cannot be empty"):
            DomRenderingEngine.audit_scripts(HydrationBudgetRequest(url="https://example.com", html="   "))

    def test_audit_scripts_execution_types(self):
        """Identifies INLINE, MODULE, ASYNC, DEFER, and RENDER_BLOCKING scripts."""
        html = """
        <html>
          <head>
            <!-- Render blocking -->
            <script src="/static/bundle.js"></script>
            <!-- Deferred -->
            <script src="/static/app.js" defer></script>
            <!-- Async -->
            <script src="/static/analytics.js" async></script>
            <!-- Module -->
            <script src="/static/runtime.js" type="module"></script>
          </head>
          <body>
            <!-- Inline -->
            <script>console.log('inline execution');</script>
          </body>
        </html>
        """
        req = HydrationBudgetRequest(url="https://example.com", html=html)
        res = DomRenderingEngine.audit_scripts(req)

        assert res.total_scripts == 5
        assert res.render_blocking_count == 1
        assert res.defer_count == 1
        assert res.async_count == 1
        assert res.module_count == 1
        assert res.inline_count == 1

        render_blocking_items = [s for s in res.scripts if s.execution_type == ScriptExecutionType.RENDER_BLOCKING]
        assert len(render_blocking_items) == 1
        assert render_blocking_items[0].risk_level == "high"

    def test_audit_scripts_third_party_vendor_detection(self):
        """Recognizes major analytics, ads, and tracking vendors from domain patterns."""
        html = """
        <html>
          <head>
            <script src="https://www.googletagmanager.com/gtm.js?id=GTM-12345" async></script>
            <script src="https://www.google-analytics.com/analytics.js" async></script>
            <script src="https://connect.facebook.net/en_US/fbevents.js"></script>
            <script src="https://static.hotjar.com/c/hotjar-999.js" async></script>
            <script src="https://www.clarity.ms/tag/abcd123" async></script>
            <script src="https://external-service.com/widget.js" async></script>
          </head>
        </html>
        """
        req = HydrationBudgetRequest(url="https://example.com", html=html)
        res = DomRenderingEngine.audit_scripts(req)

        assert res.third_party_count == 6

        vendor_names = {s.vendor_name for s in res.scripts if s.is_third_party}
        assert "Google Tag Manager" in vendor_names
        assert "Google Analytics" in vendor_names
        assert "Meta (Facebook) Pixel" in vendor_names
        assert "Hotjar" in vendor_names
        assert "Microsoft Clarity" in vendor_names
        assert "external-service.com" in vendor_names

        # Facebook Pixel without async/defer should be high risk
        fb_item = next(s for s in res.scripts if s.vendor_name == "Meta (Facebook) Pixel")
        assert fb_item.risk_level == "high"

    def test_audit_scripts_heavy_inline_script(self):
        """Inline script with >10,000 characters is flagged with medium risk and extraction advice."""
        heavy_code = "var data = " + ("'x'" * 12000) + ";"
        html = f"<html><body><script>{heavy_code}</script></body></html>"

        req = HydrationBudgetRequest(url="https://example.com", html=html)
        res = DomRenderingEngine.audit_scripts(req)

        inline_item = res.scripts[0]
        assert inline_item.execution_type == ScriptExecutionType.INLINE
        assert inline_item.char_length > 10000
        assert inline_item.risk_level == "medium"
        assert "Extract into an external cached JavaScript bundle" in (inline_item.recommendation or "")

    def test_audit_scripts_budget_exceeded(self):
        """Exceeding estimated main-thread budget flags budget_exceeded and reduces health score."""
        # 10 render-blocking scripts + 2000 KB JS payload
        scripts_html = "".join([f"<script src='/lib/sync_{i}.js'></script>" for i in range(10)])
        html = f"<html><head>{scripts_html}</head></html>"

        req = HydrationBudgetRequest(
            url="https://example.com",
            html=html,
            estimated_js_kb=2000.0,
            main_thread_budget_ms=2500.0,
        )
        res = DomRenderingEngine.audit_scripts(req)

        assert res.budget_exceeded is True
        assert res.estimated_parse_compile_ms > 2500.0
        assert res.hydration_health_score < 60.0
        assert any("exceeds the budget" in r for r in res.recommendations)

    def test_audit_scripts_optimal_configuration(self):
        """Optimal script configuration achieves high health score and passes budget."""
        html = """
        <html>
          <head>
            <script src="/static/app.js" defer></script>
          </head>
        </html>
        """
        req = HydrationBudgetRequest(url="https://example.com", html=html, estimated_js_kb=150.0)
        res = DomRenderingEngine.audit_scripts(req)

        assert res.budget_exceeded is False
        assert res.hydration_health_score >= 90.0
        assert res.render_blocking_count == 0

    def test_audit_scripts_excessive_inlines(self):
        """More than 10 inline scripts penalize score and produce inline bloat recommendation."""
        inlines = "".join([f"<script>var script_{i} = {i};</script>" for i in range(12)])
        html = f"<html><head>{inlines}</head></html>"
        req = HydrationBudgetRequest(url="https://example.com", html=html)
        res = DomRenderingEngine.audit_scripts(req)

        assert res.inline_count == 12
        assert res.hydration_health_score <= 90.0
        assert any("Excessive inline script elements discovered" in r for r in res.recommendations)

    def test_audit_scripts_blocking_third_party_specialized_recommendation(self):
        """Blocking third-party script generates specialized offloading recommendation."""
        html = "<html><head><script src='https://connect.facebook.net/en_US/fbevents.js'></script></head></html>"
        req = HydrationBudgetRequest(url="https://example.com", html=html)
        res = DomRenderingEngine.audit_scripts(req)

        fb = res.scripts[0]
        assert fb.is_third_party is True
        assert fb.execution_type == ScriptExecutionType.RENDER_BLOCKING
        assert "blocking DOM rendering" in (fb.recommendation or "")
        assert "Partytown" in (fb.recommendation or "")



# =============================================================================
# Unit Tests: Standards Catalog
# =============================================================================


class TestStandardsCatalog:
    def test_get_catalog(self):
        """Standards catalog returns comprehensive thresholds, WRS guidelines, and best practices."""
        catalog = DomRenderingEngine.get_catalog()

        assert isinstance(catalog, DomOptimizationCatalogResponse)
        assert catalog.dom_depth_thresholds["optimal_max_depth"] == 32
        assert catalog.dom_depth_thresholds["warning_total_nodes"] == 1400
        assert "render_blocking" in catalog.script_execution_types
        assert "googletagmanager.com" in catalog.recognized_third_parties
        assert len(catalog.wrs_guidelines) >= 4
        assert len(catalog.best_practices) >= 4


# =============================================================================
# Route Integration Tests: FastAPI Endpoints
# =============================================================================


class TestDomRenderingRoutes:
    def test_route_audit_dom_success(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-dom returns 200 and valid DomComplexityResponse."""
        payload = {
            "url": "https://example.com/home",
            "html": "<html><body><header><h1>Title</h1></header><main><p>Body text</p></main></body></html>",
            "max_depth_threshold": 32,
            "max_nodes_threshold": 800,
        }
        response = client.post("/api/v1/dom-rendering/audit-dom", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert data["url"] == "https://example.com/home"
        assert data["max_depth"] >= 3
        assert data["total_nodes"] >= 4
        assert data["risk_band"] == "safe"
        assert "deepest_path" in data

    def test_route_audit_dom_validation_error(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-dom with empty HTML returns 400 Bad Request."""
        payload = {
            "url": "https://example.com/empty",
            "html": "",
        }
        response = client.post("/api/v1/dom-rendering/audit-dom", json=payload)
        assert response.status_code == 400
        assert "HTML document content cannot be empty" in response.json()["detail"]

    def test_route_audit_dom_server_error(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-dom handles unexpected exceptions with 500."""
        with patch.object(DomRenderingEngine, "audit_dom", side_effect=RuntimeError("DOM parser crashed")):
            payload = {"url": "https://example.com/error", "html": "<p>Content</p>"}
            response = client.post("/api/v1/dom-rendering/audit-dom", json=payload)
            assert response.status_code == 500
            assert "Failed to audit DOM complexity" in response.json()["detail"]

    def test_route_audit_scripts_success(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-scripts returns 200 and valid HydrationBudgetResponse."""
        payload = {
            "url": "https://example.com/scripts",
            "html": "<html><head><script src='https://www.googletagmanager.com/gtm.js?id=GTM-TEST' async></script></head><body><script>console.log(1);</script></body></html>",
            "estimated_js_kb": 250.0,
            "main_thread_budget_ms": 2500.0,
        }
        response = client.post("/api/v1/dom-rendering/audit-scripts", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert data["url"] == "https://example.com/scripts"
        assert data["total_scripts"] == 2
        assert data["third_party_count"] == 1
        assert data["hydration_health_score"] > 0

    def test_route_audit_scripts_validation_error(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-scripts with empty URL returns 400 Bad Request."""
        payload = {
            "url": "",
            "html": "<script>alert(1)</script>",
        }
        response = client.post("/api/v1/dom-rendering/audit-scripts", json=payload)
        assert response.status_code == 400
        assert "URL cannot be empty" in response.json()["detail"]

    def test_route_audit_scripts_server_error(self, client: TestClient):
        """POST /api/v1/dom-rendering/audit-scripts handles unexpected exceptions with 500."""
        with patch.object(DomRenderingEngine, "audit_scripts", side_effect=RuntimeError("Hydration parser crashed")):
            payload = {"url": "https://example.com/error", "html": "<script>alert(1)</script>"}
            response = client.post("/api/v1/dom-rendering/audit-scripts", json=payload)
            assert response.status_code == 500
            assert "Failed to evaluate script hydration budget" in response.json()["detail"]

    def test_route_catalog_success(self, client: TestClient):
        """GET /api/v1/dom-rendering/catalog returns 200 and complete standards catalog."""
        response = client.get("/api/v1/dom-rendering/catalog")
        assert response.status_code == 200

        data = response.json()
        assert "dom_depth_thresholds" in data
        assert "recognized_third_parties" in data
        assert "wrs_guidelines" in data

    def test_route_catalog_server_error(self, client: TestClient):
        """GET /api/v1/dom-rendering/catalog handles unexpected exceptions with sanitized 500."""
        with patch.object(DomRenderingEngine, "get_catalog", side_effect=RuntimeError("Catalog failure")):
            response = client.get("/api/v1/dom-rendering/catalog")
            assert response.status_code == 500
            assert response.json()["detail"] == "Failed to retrieve DOM optimization catalog."
            assert "Catalog failure" not in response.text

    def test_engine_aliases_and_critical_risk_band(self):
        """Verify method aliases and critical risk band categorization."""
        # Test critical DOM risk: extreme depth + extreme nodes + excessive fanout
        items = "".join([f"<div><span>Child {i}</span></div>" for i in range(120)])
        nested_html = f"<ul>{items}</ul>"
        for i in range(50):
            nested_html = f"<div>{nested_html}</div>"
        crit_html = f"<html><body>{nested_html}</body></html>"

        req = DomComplexityRequest(url="https://example.com/extreme", html=crit_html)
        # Call via alias
        res = DomRenderingEngine.audit_dom_tree(req)

        assert res.max_depth > 50
        assert res.risk_band in (DomComplexityRiskBand.HIGH, DomComplexityRiskBand.CRITICAL)
        assert res.wrs_timeout_risk > 50.0

    def test_hydration_excessive_inline_scripts_and_alias(self):
        """Verify inline script bloat penalty and audit_hydration alias."""
        # 12 inline script tags
        inline_scripts = "".join([f"<script>var x{i} = {i};</script>" for i in range(12)])
        # Add a first-party synchronous script
        html = f"<html><head><script src='/local/app.js'></script></head><body>{inline_scripts}</body></html>"

        req = HydrationBudgetRequest(url="https://example.com/inline-bloat", html=html)
        # Call via alias
        res = DomRenderingEngine.audit_hydration(req)

        assert res.inline_count == 12
        assert res.render_blocking_count == 1
        assert any("Excessive inline script elements" in r for r in res.recommendations)
        # First-party render blocking script recommendation check
        first_party_item = next(s for s in res.scripts if s.src == "/local/app.js")
        assert "Render-blocking synchronous script" in (first_party_item.recommendation or "")

