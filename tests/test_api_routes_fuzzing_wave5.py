"""Malformed-input & fuzzing suite for Root API routes — Wave 5 (TASK-241).

Fuzzes all 14 endpoints (9 POST + 5 GET) across 5 route modules via
``TestClient(api_app, raise_server_exceptions=False)``:
  1. src/api/routes/crawler_logs.py (POST /analyze, POST /verify-ip, GET /bots)
  2. src/api/routes/dom_rendering.py (POST /audit-dom, POST /audit-scripts, GET /catalog)
  3. src/api/routes/internal_links.py (POST /recommendations, GET /rules)
  4. src/api/routes/pagerank.py (POST /simulate, POST /audit-orphans, GET /catalog)
  5. src/api/routes/schemas_validation.py (POST /validate, POST /enrich, GET /catalog)

Verifies:
- Zero HTTP 5xx crashes on malformed JSON, invalid UTF-8, null bytes, wrong root
  types, non-finite JSON floats (NaN/Infinity/-Infinity), broken IPv6/port/control-char
  URLs, oversized payloads, empty/boundary inputs, and junk GET query params.
- Strict RFC-8259 JSON responses (rejecting NaN/Infinity tokens in response bodies).
- Non-finite float guards in `dom_rendering/audit-scripts` (`estimated_js_kb`,
  `main_thread_budget_ms`) and `crawler-logs/analyze` (`response_time_ms`) return HTTP 422.
- Sanitized 500 responses never leak secrets, internal paths, or Python tracebacks.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.crawler_log_engine import CrawlerLogEngine
from src.api.dom_rendering_engine import DomRenderingEngine
from src.api.internal_link_engine import InternalLinkEngine
from src.api.main import app as api_app
from src.api.pagerank_engine import PageRankEngine
from src.api.schema_validator import SchemaValidatorEngine
from src.middleware_security import RateLimitingMiddleware

TRACEBACK_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "ValueError:",
    "KeyError:",
    "TypeError:",
)
LEAK_SENTINEL = "psycopg2.OperationalError: token=sk-live-wave5-secret /etc/seo/prod.key"
LEAK_FRAGMENTS = ("sk-live-wave5-secret", "/etc/seo/prod.key", "psycopg2.OperationalError")

WAVE5_POST_ENDPOINTS = (
    "/api/v1/crawler-logs/analyze",
    "/api/v1/crawler-logs/verify-ip",
    "/api/v1/dom-rendering/audit-dom",
    "/api/v1/dom-rendering/audit-scripts",
    "/api/v1/links/recommendations",
    "/api/v1/internal-pagerank/simulate",
    "/api/v1/internal-pagerank/audit-orphans",
    "/api/v1/schemas/validate",
    "/api/v1/schemas/enrich",
)

WAVE5_GET_ENDPOINTS = (
    "/api/v1/crawler-logs/bots",
    "/api/v1/dom-rendering/catalog",
    "/api/v1/links/rules",
    "/api/v1/internal-pagerank/catalog",
    "/api/v1/schemas/catalog",
)

MALFORMED_RAW_BODIES = (
    ("truncated_json", b"{bad json"),
    ("empty_body", b""),
    ("null_literal", b"null"),
    ("list_literal", b"[]"),
    ("int_literal", b"42"),
    ("str_literal", b'"not-an-object"'),
    ("empty_object", b"{}"),
    ("raw_null_byte", b'{"a": "\x00"}'),
    ("invalid_utf8", b'\xff\xfe{"url": "bad"}'),
)

MALFORMED_URLS = (
    "http://[::1",
    "https://[::1:99999/path",
    "http://example.com:99999/page",
    "http://example.com:abc/page",
    "https://example.com/\x00evil",
    "https://example.com/\r\nX-Injected: 1",
    "javascript:alert(1)",
    "   ",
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
    with TestClient(api_app, raise_server_exceptions=False) as test_client:
        yield test_client


def _strict_parse_json(text: str) -> Any:
    def _reject_const(tok: str) -> Any:
        raise AssertionError(f"Non-RFC8259 JSON constant in response: {tok}")

    return json.loads(text, parse_constant=_reject_const)


def _assert_no_500_or_leak(response: Any, allowed_statuses: tuple[int, ...] = (200, 400, 404, 422)) -> Any:
    assert response.status_code < 500, f"Unexpected 5xx ({response.status_code}): {response.text[:300]}"
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected {allowed_statuses}): {response.text[:300]}"
    )
    for marker in TRACEBACK_MARKERS:
        assert marker not in response.text
    return _strict_parse_json(response.text)


class TestWave5MalformedRawBodies:
    @pytest.mark.parametrize("endpoint", WAVE5_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_malformed_or_wrong_type_body_never_500s(
        self, client: TestClient, endpoint: str, case_name: str, raw_body: bytes
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        _assert_no_500_or_leak(resp, (400, 422))


class TestWave5NonFiniteFloatFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json,expected_statuses",
        [
            (
                "/api/v1/crawler-logs/analyze",
                '{"entries": [{"ip": "66.249.66.1", "path": "/page", "status_code": 200, '
                '"user_agent": "Googlebot/2.1", "response_time_ms": Infinity}]}',
                (422,),
            ),
            (
                "/api/v1/crawler-logs/analyze",
                '{"entries": [{"ip": "66.249.66.1", "path": "/page", "status_code": 200, '
                '"user_agent": "Googlebot/2.1", "response_time_ms": NaN}]}',
                (422,),
            ),
            (
                "/api/v1/crawler-logs/verify-ip",
                '{"ip": NaN, "user_agent": Infinity}',
                (422,),
            ),
            (
                "/api/v1/dom-rendering/audit-dom",
                '{"url": "https://example.com/", "html": "<p>ok</p>", "max_depth_threshold": NaN}',
                (422,),
            ),
            (
                "/api/v1/dom-rendering/audit-scripts",
                '{"url": "https://example.com/", "html": "<script src=\\"https://cdn.example/a.js\\"></script>", '
                '"estimated_js_kb": Infinity}',
                (422,),
            ),
            (
                "/api/v1/dom-rendering/audit-scripts",
                '{"url": "https://example.com/", "html": "<script src=\\"https://cdn.example/a.js\\"></script>", '
                '"main_thread_budget_ms": Infinity}',
                (422,),
            ),
            (
                "/api/v1/dom-rendering/audit-scripts",
                '{"url": "https://example.com/", "html": "<p>ok</p>", "estimated_js_kb": NaN}',
                (422,),
            ),
            (
                "/api/v1/dom-rendering/audit-scripts",
                '{"url": "https://example.com/", "html": "<p>ok</p>", "main_thread_budget_ms": -Infinity}',
                (422,),
            ),
            (
                "/api/v1/links/recommendations",
                '{"target_page": {"id": "p1", "title": "SEO", "focus_keyword": "seo"}, '
                '"corpus": [{"id": "p2", "title": "Guide", "focus_keyword": "seo"}], "max_outgoing": NaN}',
                (422,),
            ),
            (
                "/api/v1/internal-pagerank/simulate",
                '{"seed_url": "https://ex.com/", "pages": ["https://ex.com/"], "links": [], "damping_factor": NaN}',
                (422,),
            ),
            (
                "/api/v1/internal-pagerank/simulate",
                '{"seed_url": "https://ex.com/", "pages": ["https://ex.com/"], "links": [], "convergence_threshold": Infinity}',
                (422,),
            ),
            (
                "/api/v1/internal-pagerank/audit-orphans",
                '{"seed_url": NaN, "pages": ["https://ex.com/"], "links": []}',
                (422,),
            ),
            (
                "/api/v1/schemas/validate",
                '{"schema_data": {"@context": "https://schema.org", "@type": "Article", "headline": "Hi", "rating": NaN}, '
                '"auto_remediate": true}',
                (200, 400, 422),
            ),
            (
                "/api/v1/schemas/enrich",
                '{"base_schema": {"@context": "https://schema.org", "@type": "Article", "headline": "Hi", "rating": Infinity}}',
                (200, 400, 422),
            ),
        ],
    )
    def test_non_finite_floats_never_500_or_emit_invalid_json(
        self, client: TestClient, endpoint: str, raw_json: str, expected_statuses: tuple[int, ...]
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_json.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        _assert_no_500_or_leak(resp, expected_statuses)


class TestWave5MalformedUrlsAndBoundaries:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_dom_rendering_and_links_and_pagerank_and_schemas_malformed_urls(
        self, client: TestClient, bad_url: str
    ) -> None:
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/dom-rendering/audit-dom",
                json={"url": bad_url, "html": f"<html><body><a href='{bad_url}'>link</a></body></html>"},
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/dom-rendering/audit-scripts",
                json={"url": bad_url, "html": f"<script src='{bad_url}'></script>"},
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/links/recommendations",
                json={
                    "target_page": {"id": "p1", "url": bad_url, "title": "SEO Guide", "focus_keyword": "seo"},
                    "corpus": [{"id": "p2", "url": bad_url, "title": "Related SEO", "focus_keyword": "seo"}],
                },
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/internal-pagerank/simulate",
                json={
                    "seed_url": bad_url,
                    "pages": [bad_url, "https://example.com/ok"],
                    "links": [{"source_url": bad_url, "target_url": "https://example.com/ok"}],
                },
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/internal-pagerank/audit-orphans",
                json={"seed_url": bad_url, "pages": [bad_url, "https://example.com/ok"], "links": []},
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/schemas/validate",
                json={
                    "schema_data": {"@context": "https://schema.org", "@type": "Article", "headline": "Test"},
                    "target_url": bad_url,
                    "auto_remediate": True,
                },
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/schemas/enrich",
                json={
                    "base_schema": {"@context": "https://schema.org", "@type": "Article", "headline": "Test"},
                    "canonical_url": bad_url,
                    "publisher_logo_url": bad_url,
                    "author_same_as": [bad_url],
                },
            )
        )

    def test_crawler_logs_oversized_and_malformed_lines(self, client: TestClient) -> None:
        huge_path = "/" + ("a" * 20000)
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/crawler-logs/analyze",
                json={
                    "raw_logs": [
                        f'66.249.66.1 - - [01/Jan/2026:00:00:00 +0000] "GET {huge_path} HTTP/1.1" 200 10 "-" "Googlebot/2.1"',
                        "completely garbage log line \x00\x01\x02",
                        '{"ip": "http://[::1", "path": "/\x00", "status_code": 500, "user_agent": "GPTBot"}',
                    ]
                },
            )
        )
        _assert_no_500_or_leak(
            client.post("/api/v1/crawler-logs/analyze", json={"raw_logs": [], "entries": []}),
            (400, 422),
        )
        _assert_no_500_or_leak(
            client.post("/api/v1/crawler-logs/verify-ip", json={"ip": "   ", "user_agent": "   "}),
            (400, 422),
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/crawler-logs/verify-ip",
                json={"ip": "http://[::1\x00" + "9" * 500, "user_agent": "Googlebot/2.1\x00" + "X" * 5000},
            )
        )

    def test_oversized_html_content_and_schema_strings(self, client: TestClient) -> None:
        deep_html = "<div>" * 150 + "<p>" + ("word " * 5000) + "</p>" + "</div>" * 150
        _assert_no_500_or_leak(
            client.post("/api/v1/dom-rendering/audit-dom", json={"url": "https://example.com/", "html": deep_html})
        )
        _assert_no_500_or_leak(
            client.post("/api/v1/schemas/validate", json={"schema_data": "{broken json \x00" + ("x" * 20000)})
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/internal-pagerank/simulate",
                json={"seed_url": "   ", "pages": [], "links": []},
            ),
            (400, 422),
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/internal-pagerank/audit-orphans",
                json={"seed_url": "   ", "pages": [], "links": []},
            ),
            (400, 422),
        )

    @pytest.mark.parametrize("endpoint", WAVE5_GET_ENDPOINTS)
    def test_get_endpoints_tolerate_junk_query_params(self, client: TestClient, endpoint: str) -> None:
        resp = client.get(f"{endpoint}?junk=1&bad=%00&url=http://[::1&limit=NaN")
        _assert_no_500_or_leak(resp, (200,))


class TestWave5Sanitized500Guarantees:
    def test_all_five_route_modules_sanitize_unexpected_500_without_leaking_secrets(
        self, client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)

        # 1. crawler_logs
        with patch.object(CrawlerLogEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.get("/api/v1/crawler-logs/bots")
        assert r1.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r1.text

        # 2. dom_rendering
        with patch.object(DomRenderingEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r2 = client.get("/api/v1/dom-rendering/catalog")
        assert r2.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r2.text

        # 3. internal_links
        with patch.object(InternalLinkEngine, "recommend_links", side_effect=RuntimeError(LEAK_SENTINEL)):
            r3 = client.post(
                "/api/v1/links/recommendations",
                json={
                    "target_page": {"id": "p1", "title": "T", "focus_keyword": "k"},
                    "corpus": [{"id": "p2", "title": "T2", "focus_keyword": "k"}],
                },
            )
        assert r3.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r3.text

        # 4. pagerank
        with patch.object(PageRankEngine, "get_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = client.get("/api/v1/internal-pagerank/catalog")
        assert r4.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r4.text

        # 5. schemas_validation (/validate hits global sanitized 500 handler)
        with patch.object(SchemaValidatorEngine, "validate", side_effect=RuntimeError(LEAK_SENTINEL)):
            r5 = client.post(
                "/api/v1/schemas/validate",
                json={"schema_data": {"@context": "https://schema.org", "@type": "Article"}},
            )
        assert r5.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r5.text
