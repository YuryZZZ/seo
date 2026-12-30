"""Malformed-input & malformed-URL hardening tests for Wave 2 root API engines (TASK-211).

Covers:
1. `src/api/analytics_engine.py` (`POST /api/v1/analytics/geo-attribution`)
2. `src/api/backlink_toxicity_engine.py` (`POST /api/v1/backlinks/audit`)
3. `src/api/dom_rendering_engine.py` (`POST /api/v1/dom-rendering/audit-scripts`)
4. `src/api/edge_prerender_engine.py` (`POST /api/v1/edge-prerender/evaluate-route`)
5. `src/api/server_timing_engine.py` (`POST /api/v1/server-timing/audit-hints`)

Also asserts via AST that ZERO unguarded `urlparse()` / `urlsplit()` calls remain
anywhere across all `src/api/*_engine.py` modules. Strictly offline / zero GCP.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.analytics_engine import EnterpriseAnalyticsEngine
from src.api.backlink_toxicity_engine import BacklinkToxicityEngine
from src.api.dom_rendering_engine import DomRenderingEngine
from src.api.edge_prerender_engine import EdgePrerenderEngine
from src.api.main import app as api_app
from src.api.schemas import (
    GeoEngineSource,
    PrerenderDecisionRequest,
    ResourceHintAuditRequest,
    ResourceHintItem,
    ResourceHintType,
)
from src.api.server_timing_engine import ServerTimingEngine
from src.middleware_security import RateLimitingMiddleware

REPO_ROOT = Path(__file__).resolve().parents[1]

MALFORMED_URLS = [
    "http://[::1",
    "https://[invalid]/page",
    "http://example.com:99999/path",
    "https://example.com:notaport/path",
    "https://example.com/ok\x00evil",
    "https://example.com/ok\r\nX-Injected: 1",
    "https://example.com/ok\x7f",
]


def _reset_rate_limiter(app: Any) -> None:
    cur = getattr(app, "middleware_stack", None)
    visited: set[int] = set()
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        if isinstance(cur, RateLimitingMiddleware):
            cur.clients.clear()
            return
        cur = getattr(cur, "app", None)


@pytest.fixture(autouse=True)
def _clean_rate_limit_buckets() -> Any:
    _reset_rate_limiter(api_app)
    yield
    _reset_rate_limiter(api_app)


@pytest.fixture(scope="module")
def client() -> Any:
    with TestClient(api_app) as test_client:
        yield test_client


def test_zero_unguarded_urlparse_or_urlsplit_across_all_api_engines() -> None:
    engine_files = sorted((REPO_ROOT / "src" / "api").glob("*_engine.py"))
    assert len(engine_files) >= 10
    violations: list[str] = []

    for path in engine_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=path.name)

        def _walk(node: ast.AST, in_try: bool) -> None:
            if isinstance(node, ast.Try):
                for child in node.body:
                    _walk(child, True)
                for handler in node.handlers:
                    _walk(handler, in_try)
                for child in node.orelse + node.finalbody:
                    _walk(child, in_try)
                return

            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
                if name in ("urlparse", "urlsplit") and not in_try:
                    violations.append(f"{path.name}:L{node.lineno} unguarded {name}()")

            for child in ast.iter_child_nodes(node):
                _walk(child, in_try)

        _walk(tree, False)

    assert violations == [], f"Unguarded URL parsing found: {violations}"


class TestAnalyticsEngineHardening:
    @pytest.mark.parametrize("bad_url", [*MALFORMED_URLS, None, 123, ""])
    def test_classify_referrer_handles_malformed_urls_and_non_strings(self, bad_url: Any) -> None:
        assert EnterpriseAnalyticsEngine._classify_referrer(bad_url) == GeoEngineSource.OTHER_AI

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_geo_attribution_route_returns_200_never_500(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/analytics/geo-attribution",
            json={
                "referrals": [
                    {"referrer_url": bad_url, "target_url": "https://acme.example.org/guide", "sessions": 5}
                ]
            },
        )
        assert resp.status_code == 200, resp.text


class TestBacklinkToxicityEngineHardening:
    @pytest.mark.parametrize("bad_url", [*MALFORMED_URLS, None, 123, ""])
    def test_extract_root_domain_handles_malformed_urls_and_non_strings(self, bad_url: Any) -> None:
        assert BacklinkToxicityEngine.extract_root_domain(bad_url) == ""

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_backlinks_audit_route_returns_200_never_500(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/backlinks/audit",
            json={
                "domain": "acme.example.org",
                "backlinks": [
                    {
                        "source_url": bad_url,
                        "target_url": "https://acme.example.org/guide",
                        "anchor_text": "acme guide",
                    }
                ],
            },
        )
        assert resp.status_code == 200, resp.text


class TestDomRenderingEngineHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_audit_scripts_handles_malformed_page_and_script_urls(self, client: TestClient, bad_url: str) -> None:
        html = f'<html><head><script src="{bad_url}"></script></head><body><h1>Test</h1></body></html>'
        resp = client.post(
            "/api/v1/dom-rendering/audit-scripts",
            json={"url": bad_url, "html": html},
        )
        assert resp.status_code == 200, resp.text
        assert DomRenderingEngine is not None


class TestEdgePrerenderEngineHardening:
    @pytest.mark.parametrize("bad_url", [*MALFORMED_URLS, ""])
    def test_evaluate_route_raises_clean_value_error_and_http_400(self, client: TestClient, bad_url: str) -> None:
        req = PrerenderDecisionRequest(url=bad_url, user_agent="Googlebot/2.1")
        with pytest.raises(ValueError):
            EdgePrerenderEngine.evaluate_route(req)

        resp = client.post(
            "/api/v1/edge-prerender/evaluate-route",
            json={"url": bad_url, "user_agent": "Googlebot/2.1"},
        )
        assert resp.status_code == 400, resp.text


class TestServerTimingEngineHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_audit_resource_hints_reports_invalid_url_without_500(self, client: TestClient, bad_url: str) -> None:
        engine = ServerTimingEngine()
        res = engine.audit_resource_hints(
            ResourceHintAuditRequest(
                hints=[ResourceHintItem(hint_type=ResourceHintType.PRECONNECT, url=bad_url)]
            )
        )
        assert "INVALID_RESOURCE_HINT_URL" in res.anti_patterns_detected

        resp = client.post(
            "/api/v1/server-timing/audit-hints",
            json={"hints": [{"hint_type": "preconnect", "url": bad_url}]},
        )
        assert resp.status_code == 200, resp.text
        assert "INVALID_RESOURCE_HINT_URL" in resp.json()["anti_patterns_detected"]
