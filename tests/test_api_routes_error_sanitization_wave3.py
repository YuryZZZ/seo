"""Wave 3 route 500 error-detail sanitization tests (TASK-171).

Verifies that all 20 endpoints across:
  - src/api/routes/sitemap.py
  - src/api/routes/redirects.py
  - src/api/routes/local_seo.py
  - src/api/routes/information_gain.py
  - src/api/routes/image_optimizer.py
log unexpected internal exceptions server-side with `exc_info=True` and return
generic sanitized HTTP 500 details (never leaking raw exception strings,
credentials, or file paths), while preserving 4xx validation / HTTPException
behavior.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.redirect_engine import RedirectEngine
from src.api.routes import image_optimizer as image_optimizer_routes
from src.api.routes import information_gain as information_gain_routes
from src.api.routes import local_seo as local_seo_routes
from src.api.routes import sitemap as sitemap_routes
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "sqlalchemy.OperationalError: token=sk-live-secret777 /etc/internal/db.conf"
LEAK_FRAGMENTS = ("sk-live-secret777", "/etc/internal/db.conf", "sqlalchemy")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "sitemap.py",
    REPO_ROOT / "src" / "api" / "routes" / "redirects.py",
    REPO_ROOT / "src" / "api" / "routes" / "local_seo.py",
    REPO_ROOT / "src" / "api" / "routes" / "information_gain.py",
    REPO_ROOT / "src" / "api" / "routes" / "image_optimizer.py",
)

_SAMPLE_ADDRESS = {
    "street_address": "100 High Street",
    "locality": "London",
    "region": "Greater London",
    "postal_code": "SW1A 1AA",
}
_SAMPLE_NAP = {
    "name": "Acme Advisory",
    "phone": "+44 20 7946 0958",
    "address": _SAMPLE_ADDRESS,
}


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


class TestSitemapRoutesSanitization:
    def test_sitemap_endpoints_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            (
                "POST",
                "/api/v1/sitemap/parse",
                {"xml_content": "<urlset><url><loc>https://acme.example.org/</loc></url></urlset>"},
                "parse_sitemap",
                "Internal server error parsing sitemap.",
            ),
            (
                "POST",
                "/api/v1/sitemap/audit-parity",
                {
                    "sitemap_urls": ["https://acme.example.org/"],
                    "crawled_pages": [{"url": "https://acme.example.org/"}],
                },
                "audit_parity",
                "Internal server error auditing sitemap parity.",
            ),
            (
                "POST",
                "/api/v1/sitemap/generate",
                {"urls": [{"loc": "https://acme.example.org/"}]},
                "generate_sitemap",
                "Internal server error generating sitemap.",
            ),
            (
                "GET",
                "/api/v1/sitemap/standards",
                None,
                "get_standards",
                "Internal server error retrieving sitemap standards.",
            ),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(sitemap_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post("/api/v1/sitemap/parse", json={"xml_content": "   "})
        assert bad_resp.status_code == 400
        assert "empty" in bad_resp.json()["detail"].lower()

        with patch.object(
            sitemap_routes.engine, "get_standards", side_effect=HTTPException(status_code=418, detail="teapot")
        ):
            http_resp = client.get("/api/v1/sitemap/standards")
        assert http_resp.status_code == 418
        assert http_resp.json()["detail"] == "teapot"


class TestRedirectsRoutesSanitization:
    def test_redirects_endpoints_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            (
                "POST",
                "/api/v1/redirects/trace",
                {"initial_url": "https://acme.example.org/old"},
                "trace_path",
                "Failed to trace redirect path.",
            ),
            (
                "POST",
                "/api/v1/redirects/audit-batch",
                {"traces": []},
                "audit_batch",
                "Failed to audit redirect batch.",
            ),
            (
                "POST",
                "/api/v1/redirects/generate-rules",
                {"redirect_pairs": [{"source": "/old", "target": "/new"}]},
                "generate_server_rules",
                "Failed to generate server rules.",
            ),
            (
                "GET",
                "/api/v1/redirects/standards",
                None,
                "get_standards_catalog",
                "Failed to fetch redirect standards catalog.",
            ),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(RedirectEngine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post("/api/v1/redirects/trace", json={"initial_url": "   "})
        assert bad_resp.status_code == 400
        assert "Initial URL" in bad_resp.json()["detail"]

        with patch.object(
            RedirectEngine, "trace_path", side_effect=ValueError("invalid redirect hop")
        ):
            val_resp = client.post("/api/v1/redirects/trace", json={"initial_url": "https://acme.example.org/old"})
        assert val_resp.status_code == 400
        assert val_resp.json()["detail"] == "invalid redirect hop"


class TestLocalSeoRoutesSanitization:
    def test_local_seo_endpoints_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            (
                "POST",
                "/api/v1/local-seo/audit-nap",
                {
                    "canonical_location": _SAMPLE_NAP,
                    "citations": [{"platform_name": "Yelp", "location": _SAMPLE_NAP}],
                },
                "audit_nap_consistency",
                "Failed to complete NAP consistency audit.",
            ),
            (
                "POST",
                "/api/v1/local-seo/generate-schema",
                {
                    "name": "Acme Advisory",
                    "url": "https://acme.example.org",
                    "telephone": "+44 20 7946 0958",
                    "address": _SAMPLE_ADDRESS,
                },
                "generate_local_business_schema",
                "Failed to generate LocalBusiness structured data.",
            ),
            (
                "POST",
                "/api/v1/local-seo/audit-page",
                {
                    "url": "https://acme.example.org/london",
                    "target_city": "London",
                    "target_state": "Greater London",
                    "body_text": "Local commercial advisory services in London.",
                },
                "audit_local_landing_page",
                "Failed to audit local landing page.",
            ),
            (
                "GET",
                "/api/v1/local-seo/standards",
                None,
                "get_standards",
                "Failed to retrieve local SEO standards.",
            ),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(local_seo_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post(
            "/api/v1/local-seo/audit-page",
            json={
                "url": "   ",
                "target_city": "London",
                "target_state": "Greater London",
                "body_text": "Body",
            },
        )
        assert bad_resp.status_code == 400
        assert "url" in bad_resp.json()["detail"].lower()


class TestInformationGainRoutesSanitization:
    def test_information_gain_endpoints_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            (
                "POST",
                "/api/v1/information-gain/audit",
                {"content": "Empirical benchmark report with 42% measured latency drop."},
                "audit_document",
                "Failed to execute Information Gain audit.",
            ),
            (
                "POST",
                "/api/v1/information-gain/freshness-decay",
                {"content": "Updated 2026 technical SEO audit guide."},
                "evaluate_freshness_decay_response",
                "Failed to evaluate content decay.",
            ),
            (
                "POST",
                "/api/v1/information-gain/compare",
                {
                    "target_content": "Original dataset of 1,200 UK construction adjudications.",
                    "competitor_contents": ["Generic overview of construction disputes."],
                },
                "compare_competitors",
                "Failed to execute competitor comparison.",
            ),
            (
                "GET",
                "/api/v1/information-gain/catalog",
                None,
                "get_catalog",
                "Failed to retrieve catalog.",
            ),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(information_gain_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post("/api/v1/information-gain/audit", json={"content": "   "})
        assert bad_resp.status_code == 400
        assert "empty" in bad_resp.json()["detail"].lower()


class TestImageOptimizerRoutesSanitization:
    def test_image_optimizer_endpoints_500_sanitized_and_4xx_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            (
                "POST",
                "/api/v1/image-optimizer/audit",
                {
                    "page_url": "https://acme.example.org/guide",
                    "images": [{"url": "https://acme.example.org/hero.jpg"}],
                },
                "audit_images",
                "Internal error processing image audit.",
            ),
            (
                "POST",
                "/api/v1/image-optimizer/generate-markup",
                {"src": "https://acme.example.org/hero.jpg", "width": 1200, "height": 630},
                "generate_responsive_markup",
                "Internal error generating responsive markup.",
            ),
            (
                "POST",
                "/api/v1/image-optimizer/generate-rules",
                {"server_type": "nginx"},
                "generate_server_rules",
                "Internal error generating server rules.",
            ),
            (
                "GET",
                "/api/v1/image-optimizer/standards",
                None,
                "get_standards",
                "Internal error retrieving image standards.",
            ),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(image_optimizer_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post("/api/v1/image-optimizer/generate-rules", json={"server_type": "invalid_srv"})
        assert bad_resp.status_code == 400
        assert "Invalid server_type" in bad_resp.json()["detail"]


def test_wave3_route_files_do_not_leak_raw_exception_in_500_responses() -> None:
    leak_detail_re = re.compile(
        r"HTTP_500_INTERNAL_SERVER_ERROR[\s\S]{0,160}detail\s*=\s*f[\"'][^\"']*\{(?:str\()?(?:e|exc|err)",
        re.MULTILINE,
    )
    for path in SANITIZED_ROUTE_FILES:
        text = path.read_text(encoding="utf-8")
        assert "{str(e)}" not in text, f"Raw {{str(e)}} leak found in {path.name}"
        assert "{str(exc)}" not in text, f"Raw {{str(exc)}} leak found in {path.name}"
        assert not leak_detail_re.search(text), f"Raw 500 detail interpolation found in {path.name}"
