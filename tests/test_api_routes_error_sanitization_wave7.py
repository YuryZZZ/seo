"""Wave 7 route 500 error-detail sanitization tests (TASK-189).

Verifies that all 18 endpoints across:
  - src/api/routes/cwv_rum.py (6 endpoints)
  - src/api/routes/outlines.py (3 endpoints)
  - src/api/routes/sitemaps.py (3 endpoints + 2 aliases)
  - src/api/routes/cwv.py (2 endpoints)
  - src/api/routes/geo.py (2 endpoints)
  - src/api/routes/content_gap.py (2 endpoints)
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
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.content_gap_engine import ContentGapEngine
from src.api.cwv_engine import CWVEngine
from src.api.cwv_rum_engine import CwvRumEngine
from src.api.geo_simulator_engine import GeoSimulatorEngine
from src.api.main import app as api_app
from src.api.outline_engine import OutlineEngine
from src.api.routes import cwv_rum as cwv_rum_routes
from src.api.sitemap_engine import SitemapEngine
from src.middleware_security import RateLimitingMiddleware

LEAK_SENTINEL = "redis.ConnectionError: token=sk-live-secret777 /etc/redis/prod.conf"
LEAK_FRAGMENTS = ("sk-live-secret777", "/etc/redis/prod.conf", "redis.ConnectionError")

REPO_ROOT = Path(__file__).resolve().parents[1]
SANITIZED_ROUTE_FILES = (
    REPO_ROOT / "src" / "api" / "routes" / "cwv_rum.py",
    REPO_ROOT / "src" / "api" / "routes" / "outlines.py",
    REPO_ROOT / "src" / "api" / "routes" / "sitemaps.py",
    REPO_ROOT / "src" / "api" / "routes" / "cwv.py",
    REPO_ROOT / "src" / "api" / "routes" / "geo.py",
    REPO_ROOT / "src" / "api" / "routes" / "content_gap.py",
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


@pytest.fixture(scope="module")
def cwv_rum_client() -> Any:
    mini = FastAPI()
    mini.include_router(cwv_rum_routes.router)
    with TestClient(mini) as test_client:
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


class TestCwvRumRoutesSanitization:
    def test_all_six_cwv_rum_endpoints_500_sanitized_and_400_preserved(
        self, cwv_rum_client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        sample = {
            "interaction_id": "ix-7",
            "event_type": "click",
            "subpart_timings": {
                "input_delay_ms": 20.0,
                "processing_duration_ms": 80.0,
                "presentation_delay_ms": 15.0,
                "total_duration_ms": 115.0,
                "dominant_subpart": "processing_duration",
            },
        }
        with patch.object(CwvRumEngine, "audit_single_interaction", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = cwv_rum_client.post("/api/v1/cwv-rum/audit-interaction", json={"interaction": sample})
        _assert_sanitized_500(r1, "Interaction audit failed.", caplog)

        caplog.clear()
        rum_body = {"url": "https://acme.example/", "interaction_samples": [sample]}
        with patch.object(CwvRumEngine, "audit_rum_corpus", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = cwv_rum_client.post("/api/v1/cwv-rum/audit", json=rum_body)
        _assert_sanitized_500(r2, "RUM corpus audit failed.", caplog)
        with patch.object(CwvRumEngine, "audit_rum_corpus", side_effect=ValueError("invalid corpus")):
            assert cwv_rum_client.post("/api/v1/cwv-rum/audit", json=rum_body).status_code == 400

        caplog.clear()
        with patch.object(CwvRumEngine, "diagnose_loaf_frames", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = cwv_rum_client.post("/api/v1/cwv-rum/audit-loaf", json={"frames": []})
        _assert_sanitized_500(r3, "LoAF audit failed.", caplog)

        caplog.clear()
        agg_body = {"beacons": [{"metric_name": "LCP", "value": 1800.0}]}
        with patch.object(CwvRumEngine, "aggregate_cwv_beacons", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = cwv_rum_client.post("/api/v1/cwv-rum/aggregate", json=agg_body)
        _assert_sanitized_500(r4, "RUM aggregation failed.", caplog)
        with patch.object(CwvRumEngine, "aggregate_cwv_beacons", side_effect=ValueError("bad beacons")):
            assert cwv_rum_client.post("/api/v1/cwv-rum/aggregate", json=agg_body).status_code == 400

        caplog.clear()
        with patch.object(CwvRumEngine, "get_standards_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r5 = cwv_rum_client.get("/api/v1/cwv-rum/standards")
        _assert_sanitized_500(r5, "Failed to retrieve standards.", caplog)

        caplog.clear()
        with patch.object(CwvRumEngine, "get_client_snippet", side_effect=RuntimeError(LEAK_SENTINEL)):
            r6 = cwv_rum_client.get("/api/v1/cwv-rum/snippet")
        _assert_sanitized_500(r6, "Failed to generate snippet.", caplog)


class TestOutlinesRoutesSanitization:
    def test_all_three_outlines_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(OutlineEngine, "generate_outline", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/outlines/generate",
                json={"topic": "Technical SEO", "primary_keyword": "technical seo"},
            )
        _assert_sanitized_500(r1, "Failed to generate content outline.", caplog)

        caplog.clear()
        with patch.object(OutlineEngine, "score_outline", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/outlines/score",
                json={"headings": ["Technical SEO Guide"], "primary_keyword": "technical seo"},
            )
        _assert_sanitized_500(r2, "Failed to score outline.", caplog)

        caplog.clear()
        with patch.object(OutlineEngine, "get_templates", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.get("/api/v1/outlines/templates")
        _assert_sanitized_500(r3, "Failed to list outline templates.", caplog)


class TestSitemapsRoutesSanitization:
    def test_all_three_sitemaps_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(SitemapEngine, "partition_sitemap", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/sitemaps/generate",
                json={"entries": [{"loc": "https://acme.example/page"}]},
            )
        _assert_sanitized_500(r1, "Failed to generate XML sitemap.", caplog)

        caplog.clear()
        with patch.object(SitemapEngine, "generate_robots_txt", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.post(
                "/api/v1/robots/generate",
                json={"rules": [{"user_agent": "*", "allow": ["/"], "disallow": []}]},
            )
        _assert_sanitized_500(r2, "Failed to generate robots.txt.", caplog)

        caplog.clear()
        with patch.object(SitemapEngine, "test_robots_path", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post(
                "/api/v1/robots/test",
                json={"robots_txt": "User-agent: *\nDisallow: /admin/", "user_agent": "Googlebot", "path": "/admin"},
            )
        _assert_sanitized_500(r3, "Failed to evaluate robots.txt path.", caplog)


class TestCwvRoutesSanitization:
    def test_both_cwv_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(CWVEngine, "diagnose", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/cwv/diagnose", json={"url": "https://acme.example/", "lcp_ms": 2100.0})
        _assert_sanitized_500(r1, "Failed to diagnose Core Web Vitals.", caplog)

        caplog.clear()
        with patch.object(CWVEngine, "get_thresholds", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.get("/api/v1/cwv/thresholds")
        _assert_sanitized_500(r2, "Failed to retrieve CWV thresholds.", caplog)


class TestGeoRoutesSanitization:
    def test_both_geo_endpoints_500_sanitized(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        with patch.object(GeoSimulatorEngine, "simulate_citation", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post(
                "/api/v1/geo/simulate",
                json={
                    "query": "enterprise seo benchmarks",
                    "content": "Valid test content with enough words to exceed the minimum threshold.",
                },
            )
        _assert_sanitized_500(r1, "Failed to simulate GEO citation.", caplog)

        caplog.clear()
        with patch.object(GeoSimulatorEngine, "get_guidelines", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.get("/api/v1/geo/guidelines")
        _assert_sanitized_500(r2, "Failed to retrieve GEO guidelines.", caplog)


class TestContentGapRoutesSanitization:
    def test_both_content_gap_endpoints_500_sanitized_and_400_preserved(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)
        gap_body = {
            "target": {"body_text": "Target page body content."},
            "competitors": [{"body_text": "Competitor page body content."}],
            "focus_keyword": "enterprise seo",
        }
        with patch.object(ContentGapEngine, "audit_content_gaps", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/content-gap/audit", json=gap_body)
        _assert_sanitized_500(r1, "Content gap audit failed.", caplog)
        with patch.object(ContentGapEngine, "audit_content_gaps", side_effect=ValueError("invalid keyword")):
            assert client.post("/api/v1/content-gap/audit", json=gap_body).status_code == 400

        caplog.clear()
        with patch.object(ContentGapEngine, "get_standards", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.get("/api/v1/content-gap/standards")
        _assert_sanitized_500(r2, "Failed to retrieve standards.", caplog)


@pytest.mark.parametrize("route_path", SANITIZED_ROUTE_FILES, ids=lambda p: p.name)
def test_no_raw_exception_interpolation_in_5xx_http_exceptions(route_path: Path) -> None:
    src_text = route_path.read_text(encoding="utf-8")
    leak_re = re.compile(
        r"HTTPException\([^)]*(?:500|503|HTTP_500|HTTP_503)[^)]*(?:\{str\((?:e|exc|err|ve)\)\}|\{(?:e|exc|err|ve)\})",
        re.DOTALL,
    )
    assert leak_re.search(src_text) is None, f"Found raw 5xx exception leak in {route_path.name}"
