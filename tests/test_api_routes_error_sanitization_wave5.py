"""Wave 5 route 500 error-detail sanitization tests (TASK-179).

Verifies that all 23 endpoints across:
  - src/api/routes/rep.py (4 endpoints)
  - src/api/routes/dom_rendering.py (3 endpoints)
  - src/api/routes/edge_prerender.py (5 endpoints)
  - src/api/routes/inp_loaf.py (3 endpoints)
  - src/api/routes/mobile.py (4 endpoints)
  - src/api/routes/cdn.py (4 endpoints)
log unexpected internal exceptions server-side with `exc_info=True` and return
generic sanitized HTTP 500 details (never leaking raw exception strings,
credentials, or internal file paths), while preserving 4xx validation errors.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.cdn_engine import CdnEngine
from src.api.dom_rendering_engine import DomRenderingEngine
from src.api.edge_prerender_engine import EdgePrerenderEngine
from src.api.main import app as api_app
from src.api.mobile_parity_engine import MobileParityEngine
from src.api.rep_engine import RepEngine
from src.api.routes import inp_loaf as inp_loaf_routes
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "psycopg2.OperationalError: token=sk-live-secret555 /var/secrets/pgpass"
LEAK_FRAGMENTS = ("sk-live-secret555", "/var/secrets/pgpass", "psycopg2")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "rep.py",
    REPO_ROOT / "src" / "api" / "routes" / "dom_rendering.py",
    REPO_ROOT / "src" / "api" / "routes" / "edge_prerender.py",
    REPO_ROOT / "src" / "api" / "routes" / "inp_loaf.py",
    REPO_ROOT / "src" / "api" / "routes" / "mobile.py",
    REPO_ROOT / "src" / "api" / "routes" / "cdn.py",
)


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


def _assert_sanitized_500(response: Any, expected_detail: str, caplog: Any) -> None:
    assert response.status_code == 500, response.text
    assert response.json()["detail"] == expected_detail
    for frag in LEAK_FRAGMENTS:
        assert frag not in response.text
    matching_records = [
        rec
        for rec in caplog.records
        if rec.levelno >= logging.ERROR and LEAK_SENTINEL in rec.getMessage()
    ]
    assert matching_records, f"Expected ERROR log containing sentinel; got {caplog.records!r}"
    assert any(rec.exc_info is not None for rec in matching_records)


class TestRepRoutesSanitization:
    def test_all_four_rep_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(RepEngine, "audit_url", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/rep/audit", json={"url": "https://acme.example/page"})
        _assert_sanitized_500(r1, "Failed to audit REP directives.", caplog)
        assert client.post("/api/v1/rep/audit", json={"url": "   "}).status_code == 400

        caplog.clear()
        batch_body = {"pages": [{"url": "https://acme.example/a"}]}
        with patch.object(RepEngine, "audit_batch", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/rep/audit-batch", json=batch_body)
        _assert_sanitized_500(r2, "Failed to audit REP batch.", caplog)
        with patch.object(RepEngine, "audit_batch", side_effect=ValueError("invalid batch")):
            assert client.post("/api/v1/rep/audit-batch", json=batch_body).status_code == 400

        caplog.clear()
        with patch.object(RepEngine, "generate_rule", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post("/api/v1/rep/generate", json={"format": "nginx"})
        _assert_sanitized_500(r3, "Failed to generate REP code.", caplog)
        with patch.object(RepEngine, "generate_rule", side_effect=ValueError("bad rule")):
            assert client.post("/api/v1/rep/generate", json={"format": "nginx"}).status_code == 400

        caplog.clear()
        with patch.object(RepEngine, "get_standards_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = client.get("/api/v1/rep/standards")
        _assert_sanitized_500(r4, "Failed to fetch REP standards catalog.", caplog)


class TestDomRenderingRoutesSanitization:
    def test_all_three_dom_rendering_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(DomRenderingEngine, "audit_dom", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/dom-rendering/audit-dom",
                json={"url": "https://acme.example/", "html": "<html><body><h1>Hi</h1></body></html>"},
            )
        _assert_sanitized_500(r1, "Failed to audit DOM complexity.", caplog)
        with patch.object(DomRenderingEngine, "audit_dom", side_effect=ValueError("empty html")):
            assert (
                client.post(
                    "/api/v1/dom-rendering/audit-dom",
                    json={"url": "https://acme.example/", "html": "<html></html>"},
                ).status_code
                == 400
            )

        caplog.clear()
        with patch.object(DomRenderingEngine, "audit_scripts", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/dom-rendering/audit-scripts",
                json={"url": "https://acme.example/", "html": "<html><body></body></html>"},
            )
        _assert_sanitized_500(r2, "Failed to evaluate script hydration budget.", caplog)
        with patch.object(DomRenderingEngine, "audit_scripts", side_effect=ValueError("bad url")):
            assert (
                client.post(
                    "/api/v1/dom-rendering/audit-scripts",
                    json={"url": "https://acme.example/", "html": "<html></html>"},
                ).status_code
                == 400
            )

        caplog.clear()
        with patch.object(DomRenderingEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/dom-rendering/catalog")
        _assert_sanitized_500(r3, "Failed to retrieve DOM optimization catalog.", caplog)


class TestEdgePrerenderRoutesSanitization:
    def test_all_five_edge_prerender_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(EdgePrerenderEngine, "detect_crawler", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/edge-prerender/detect-bot", json={"user_agent": "Googlebot/2.1"})
        _assert_sanitized_500(r1, "Failed to classify User-Agent.", caplog)

        caplog.clear()
        with patch.object(EdgePrerenderEngine, "evaluate_routing", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/edge-prerender/evaluate-route",
                json={"url": "https://acme.example/app", "user_agent": "Googlebot/2.1"},
            )
        _assert_sanitized_500(r2, "Failed to evaluate edge routing.", caplog)
        assert (
            client.post(
                "/api/v1/edge-prerender/evaluate-route",
                json={"url": "   ", "user_agent": "Googlebot/2.1"},
            ).status_code
            == 400
        )

        caplog.clear()
        with patch.object(EdgePrerenderEngine, "audit_parity", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post(
                "/api/v1/edge-prerender/audit-parity",
                json={
                    "url": "https://acme.example/",
                    "prerendered_html": "<h1>Hello</h1>",
                    "client_html": "<h1>Hello</h1>",
                },
            )
        _assert_sanitized_500(r3, "Failed to audit content parity.", caplog)
        assert (
            client.post(
                "/api/v1/edge-prerender/audit-parity",
                json={"url": "   ", "prerendered_html": "<h1>A</h1>", "client_html": "<h1>A</h1>"},
            ).status_code
            == 400
        )

        caplog.clear()
        with patch.object(EdgePrerenderEngine, "generate_rules", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = client.post("/api/v1/edge-prerender/generate-rules", json={"platform": "cloudflare_workers"})
        _assert_sanitized_500(r4, "Failed to generate edge rules.", caplog)

        caplog.clear()
        with patch.object(EdgePrerenderEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r5 = client.get("/api/v1/edge-prerender/catalog")
        _assert_sanitized_500(r5, "Failed to retrieve catalog.", caplog)


class TestInpLoafRoutesSanitization:
    def test_all_three_inp_loaf_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        sample = {
            "interaction_id": "ix-1",
            "event_type": "click",
            "subpart_timings": {
                "input_delay_ms": 40.0,
                "processing_duration_ms": 120.0,
                "presentation_delay_ms": 30.0,
                "total_duration_ms": 190.0,
                "dominant_subpart": "processing_duration",
            },
        }
        with patch.object(inp_loaf_routes.engine, "audit_rum_corpus", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/inp-loaf/audit",
                json={"url": "https://acme.example/", "interaction_samples": [sample]},
            )
        _assert_sanitized_500(r1, "Failed to execute RUM INP audit.", caplog)
        assert (
            client.post("/api/v1/inp-loaf/audit", json={"url": "   ", "interaction_samples": [sample]}).status_code
            == 400
        )

        caplog.clear()
        with patch.object(
            inp_loaf_routes.engine, "diagnose_single_interaction", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            r2 = client.post("/api/v1/inp-loaf/interaction", json={"interaction": sample})
        _assert_sanitized_500(r2, "Failed to diagnose interaction.", caplog)
        bad_sample = dict(sample, interaction_id="   ")
        assert client.post("/api/v1/inp-loaf/interaction", json={"interaction": bad_sample}).status_code == 400

        caplog.clear()
        with patch.object(inp_loaf_routes.engine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/inp-loaf/standards")
        _assert_sanitized_500(r3, "Failed to retrieve standards catalog.", caplog)


class TestMobileRoutesSanitization:
    def test_all_four_mobile_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(MobileParityEngine, "audit", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/mobile/audit",
                json={"url": "https://acme.example/", "html": "<html><body>Hi</body></html>"},
            )
        _assert_sanitized_500(r1, "Failed to audit mobile page.", caplog)
        with patch.object(MobileParityEngine, "audit", side_effect=ValueError("invalid mobile html")):
            assert (
                client.post(
                    "/api/v1/mobile/audit",
                    json={"url": "https://acme.example/", "html": "<html></html>"},
                ).status_code
                == 400
            )

        caplog.clear()
        with patch.object(MobileParityEngine, "audit_parity_endpoint", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/mobile/audit-parity",
                json={
                    "url": "https://acme.example/",
                    "desktop_html": "<html><body>Desktop</body></html>",
                    "mobile_html": "<html><body>Mobile</body></html>",
                },
            )
        _assert_sanitized_500(r2, "Failed to audit viewport parity.", caplog)
        with patch.object(MobileParityEngine, "audit_parity_endpoint", side_effect=ValueError("empty html")):
            assert (
                client.post(
                    "/api/v1/mobile/audit-parity",
                    json={
                        "url": "https://acme.example/",
                        "desktop_html": "<html></html>",
                        "mobile_html": "<html></html>",
                    },
                ).status_code
                == 400
            )

        caplog.clear()
        with patch.object(MobileParityEngine, "generate_fixes", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post("/api/v1/mobile/generate-fixes", json={})
        _assert_sanitized_500(r3, "Failed to generate mobile fixes.", caplog)

        caplog.clear()
        with patch.object(MobileParityEngine, "get_standards", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = client.get("/api/v1/mobile/standards")
        _assert_sanitized_500(r4, "Failed to retrieve mobile standards.", caplog)


class TestCdnRoutesSanitization:
    def test_all_four_cdn_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(CdnEngine, "audit_resource", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/cdn/audit",
                json={"url": "https://acme.example/", "headers": {"Cache-Control": "public, max-age=3600"}},
            )
        _assert_sanitized_500(r1, "Failed to audit CDN headers.", caplog)
        with patch.object(CdnEngine, "audit_resource", side_effect=ValueError("bad url")):
            assert (
                client.post(
                    "/api/v1/cdn/audit",
                    json={"url": "https://acme.example/", "headers": {}},
                ).status_code
                == 400
            )

        caplog.clear()
        batch_payload = {"items": [{"url": "https://acme.example/", "headers": {}}]}
        with patch.object(CdnEngine, "audit_batch", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post("/api/v1/cdn/audit-batch", json=batch_payload)
        _assert_sanitized_500(r2, "Failed to execute CDN batch audit.", caplog)
        with patch.object(CdnEngine, "audit_batch", side_effect=ValueError("bad batch")):
            assert client.post("/api/v1/cdn/audit-batch", json=batch_payload).status_code == 400

        caplog.clear()
        rule_payload = {"resource_type": "html", "max_age": 3600}
        with patch.object(CdnEngine, "generate_rules", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post("/api/v1/cdn/generate-rules", json=rule_payload)
        _assert_sanitized_500(r3, "Failed to generate CDN rules.", caplog)
        with patch.object(CdnEngine, "generate_rules", side_effect=ValueError("bad rule")):
            assert client.post("/api/v1/cdn/generate-rules", json=rule_payload).status_code == 400

        caplog.clear()
        with patch.object(CdnEngine, "get_standards", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = client.get("/api/v1/cdn/standards")
        _assert_sanitized_500(r4, "Failed to retrieve CDN standards.", caplog)


@pytest.mark.parametrize("route_path", SANITIZED_ROUTE_FILES, ids=lambda p: p.name)
def test_no_raw_exception_interpolation_in_5xx_http_exceptions(route_path: Path) -> None:
    src_text = route_path.read_text(encoding="utf-8")
    leak_re = re.compile(
        r"HTTPException\([^)]*(?:500|503|HTTP_500|HTTP_503)[^)]*(?:\{str\((?:e|exc|err|ve)\)\}|\{(?:e|exc|err|ve)\})",
        re.DOTALL,
    )
    assert leak_re.search(src_text) is None, f"Found raw 5xx exception leak in {route_path.name}"
