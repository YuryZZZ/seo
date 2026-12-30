"""Wave 2 route 500 error-detail sanitization tests (TASK-168).

Verifies that all 20 endpoints across:
  - src/api/routes/analytics.py
  - src/api/routes/backlinks.py
  - src/api/routes/content_creator.py
  - src/api/routes/paa.py
  - src/api/routes/serp_preview.py
log unexpected internal exceptions server-side with `exc_info=True` and return
generic sanitized HTTP 500 details (never leaking raw exception strings,
credentials, or file paths), while preserving 4xx validation error behavior.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.analytics.reporter import AnalyticsReporter
from src.api.analytics_engine import EnterpriseAnalyticsEngine
from src.api.backlink_toxicity_engine import BacklinkToxicityEngine
from src.api.content_creator_engine import ContentCreatorEngine
from src.api.main import app as api_app
from src.api.routes import paa as paa_routes
from src.api.routes import serp_preview as serp_preview_routes
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "sqlalchemy.OperationalError: token=sk-live-secret999 /etc/internal/db.conf"
LEAK_FRAGMENTS = ("sk-live-secret999", "/etc/internal/db.conf", "sqlalchemy")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "analytics.py",
    REPO_ROOT / "src" / "api" / "routes" / "backlinks.py",
    REPO_ROOT / "src" / "api" / "routes" / "content_creator.py",
    REPO_ROOT / "src" / "api" / "routes" / "paa.py",
    REPO_ROOT / "src" / "api" / "routes" / "serp_preview.py",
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


class TestAnalyticsRoutesSanitization:
    def test_legacy_get_analytics_500_sanitized(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(AnalyticsReporter, "fetch_ga4_metrics", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.get("/api/v1/analytics", params={"url": "https://acme.example.org/guide"})
        _assert_sanitized_500(resp, "Analytics retrieval and analysis failed.", caplog)

    def test_analytics_audit_500_sanitized_and_400_preserved(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(EnterpriseAnalyticsEngine, "audit_performance", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.post("/api/v1/analytics/audit", json={"site_url": "https://acme.example.org"})
        _assert_sanitized_500(resp, "Failed to execute analytics audit.", caplog)

        bad_resp = client.post("/api/v1/analytics/audit", json={"site_url": "   "})
        assert bad_resp.status_code == 400
        assert "site_url" in bad_resp.json()["detail"]

    def test_analytics_anomalies_500_sanitized_and_400_preserved(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        payload = {"metrics": [{"date": "2026-12-01", "metric_name": "clicks", "value": 120.0}]}
        with patch.object(EnterpriseAnalyticsEngine, "detect_anomalies", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.post("/api/v1/analytics/anomalies", json=payload)
        _assert_sanitized_500(resp, "Failed to detect analytics anomalies.", caplog)

        with patch.object(EnterpriseAnalyticsEngine, "detect_anomalies", side_effect=ValueError("invalid series")):
            val_resp = client.post("/api/v1/analytics/anomalies", json=payload)
        assert val_resp.status_code == 400
        assert val_resp.json()["detail"] == "invalid series"

    def test_analytics_geo_attribution_500_sanitized(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        payload = {
            "referrals": [
                {"referrer_url": "https://perplexity.ai/search?q=seo", "target_url": "https://acme.example.org/"}
            ]
        }
        with patch.object(
            EnterpriseAnalyticsEngine, "attribute_geo_referrals", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            resp = client.post("/api/v1/analytics/geo-attribution", json=payload)
        _assert_sanitized_500(resp, "Failed to attribute GEO analytics.", caplog)

    def test_analytics_standards_500_sanitized(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(
            EnterpriseAnalyticsEngine, "get_analytics_standards", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            resp = client.get("/api/v1/analytics/standards")
        _assert_sanitized_500(resp, "Failed to retrieve analytics standards.", caplog)


class TestBacklinksRoutesSanitization:
    def test_backlinks_audit_500_sanitized_and_400_preserved(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(BacklinkToxicityEngine, "audit_backlinks", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.post("/api/v1/backlinks/audit", json={"domain": "acme.example.org", "backlinks": []})
        _assert_sanitized_500(resp, "Failed to audit backlink profile.", caplog)

        bad_resp = client.post("/api/v1/backlinks/audit", json={"domain": "   ", "backlinks": []})
        assert bad_resp.status_code == 400
        assert "Domain" in bad_resp.json()["detail"]

    def test_backlinks_generate_disavow_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        payload = {"domain": "acme.example.org", "disavow_domains": ["spam.example.net"]}
        with patch.object(BacklinkToxicityEngine, "generate_disavow_file", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.post("/api/v1/backlinks/generate-disavow", json=payload)
        _assert_sanitized_500(resp, "Failed to generate disavow file.", caplog)

        bad_resp = client.post("/api/v1/backlinks/generate-disavow", json={"domain": "acme.example.org"})
        assert bad_resp.status_code == 400

    def test_backlinks_toxic_patterns_500_sanitized(self, client: TestClient, caplog: Any) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(BacklinkToxicityEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            resp = client.get("/api/v1/backlinks/toxic-patterns")
        _assert_sanitized_500(resp, "Failed to fetch backlink pattern catalog.", caplog)


class TestContentCreatorRoutesSanitization:
    def test_content_creator_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            ("POST", "/api/v1/content-creator/synthesize", {"primary_keyword": "enterprise seo"}, "synthesize_draft", "Content synthesis error."),
            ("POST", "/api/v1/content-creator/audit-readability", {"content": "Short readable test text."}, "audit_readability", "Readability audit error."),
            ("POST", "/api/v1/content-creator/generate-metadata", {"primary_keyword": "enterprise seo"}, "generate_metadata", "Metadata generation error."),
            ("GET", "/api/v1/content-creator/standards", None, "get_standards", "Standards retrieval error."),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(ContentCreatorEngine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        with patch.object(ContentCreatorEngine, "synthesize_draft", side_effect=ValueError("bad brief")):
            val_resp = client.post("/api/v1/content-creator/synthesize", json={"primary_keyword": "enterprise seo"})
        assert val_resp.status_code == 400
        assert val_resp.json()["detail"] == "bad brief"


class TestPaaRoutesSanitization:
    def test_paa_endpoints_500_sanitized_and_400_preserved(self, client: TestClient, caplog: Any) -> None:
        cases = [
            ("POST", "/api/v1/paa/classify-intent", {"query": "how to audit seo"}, "classify_intent", "Search intent classification failed."),
            ("POST", "/api/v1/paa/cluster", {"query": "seo audit", "questions": [{"question": "What is technical SEO?"}]}, "cluster_questions", "PAA question clustering failed."),
            ("POST", "/api/v1/paa/generate-faq-schema", {"questions": [{"question": "What is technical SEO?", "answer": "Optimizing crawlability."}]}, "generate_faq_schema", "FAQ schema generation failed."),
            ("GET", "/api/v1/paa/standards", None, "get_standards", "Failed to retrieve PAA standards."),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(paa_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        with patch.object(paa_routes.engine, "classify_intent", side_effect=ValueError("empty query")):
            val_resp = client.post("/api/v1/paa/classify-intent", json={"query": "how to audit seo"})
        assert val_resp.status_code == 400
        assert val_resp.json()["detail"] == "empty query"


class TestSerpPreviewRoutesSanitization:
    def test_serp_preview_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        cases = [
            ("POST", "/api/v1/serp-preview/preview", {"title": "SEO Audit Guide", "url": "https://acme.example.org/seo"}, "generate_preview", "Failed to generate SERP preview."),
            ("POST", "/api/v1/serp-preview/optimize-title", {"title": "SEO Audit Guide"}, "optimize_title", "Failed to optimize title."),
            ("POST", "/api/v1/serp-preview/pixel-width", {"text": "SEO Audit Guide"}, "calculate_pixel_width", "Failed to measure pixel width."),
            ("GET", "/api/v1/serp-preview/standards", None, "get_standards_catalog", "Failed to retrieve SERP standards."),
        ]
        for method, path, payload, engine_fn, expected_detail in cases:
            caplog.clear()
            caplog.set_level(logging.ERROR)
            with patch.object(serp_preview_routes.engine, engine_fn, side_effect=RuntimeError(LEAK_SENTINEL)):
                resp = client.post(path, json=payload) if method == "POST" else client.get(path)
            _assert_sanitized_500(resp, expected_detail, caplog)

        bad_resp = client.post("/api/v1/serp-preview/preview", json={"title": "   ", "url": "https://acme.example.org"})
        assert bad_resp.status_code == 400
        assert "Title tag" in bad_resp.json()["detail"]


def test_wave2_route_files_do_not_leak_raw_exception_in_500_responses() -> None:
    for path in SANITIZED_ROUTE_FILES:
        text = path.read_text(encoding="utf-8")
        assert "{str(e)}" not in text, f"Raw {{str(e)}} leak found in {path.name}"
        assert "{str(exc)}" not in text, f"Raw {{str(exc)}} leak found in {path.name}"
