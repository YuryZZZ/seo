"""Malformed-input & fuzzing suite for Wave 11 Root API routes (TASK-249).

Fuzzes all 20 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/news_seo.py` (4 endpoints)
  - `src/api/routes/orchestration.py` (4 endpoints — strictly offline / dry_run & phase_id=0)
  - `src/api/routes/outlines.py` (3 endpoints)
  - `src/api/routes/podcast_seo.py` (5 endpoints)
  - `src/api/routes/rep.py` (4 endpoints)

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) + strict RFC-8259 response validation
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, whitespace)
  - Malformed XML/DOCTYPE RSS feeds, oversized strings, boundary phase IDs, and wrong nested types
  - Sanitized 500 error-detail guarantees (zero raw exception/secret/traceback leaks across POST & GET)

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.outline_engine import OutlineEngine
from src.api.rep_engine import RepEngine
from src.api.routes import orchestration as orchestration_route
from src.middleware_security import RateLimitingMiddleware
from src.news_seo import EnterpriseNewsSEOEngine
from src.podcast_seo import EnterprisePodcastAudioSEOEngine

TRACEBACK_AND_SECRET_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "ValueError:",
    "KeyError:",
    "TypeError:",
    "ZeroDivisionError",
    "SUPER_SECRET_TOKEN_999",
    "DB_PASSWORD=",
)

ALL_WAVE11_POST_ENDPOINTS = (
    "/api/v1/news/audit",
    "/api/v1/news/generate-schema",
    "/api/v1/news/generate-liveblog",
    "/api/v1/orchestration/phase/0",
    "/api/v1/orchestration/pipeline",
    "/api/v1/outlines/generate",
    "/api/v1/outlines/score",
    "/api/v1/podcast/audit",
    "/api/v1/podcast/rss-check",
    "/api/v1/podcast/generate-schema",
    "/api/v1/podcast/generate-webvtt",
    "/api/v1/rep/audit",
    "/api/v1/rep/audit-batch",
    "/api/v1/rep/generate",
)

ALL_WAVE11_GET_ENDPOINTS = (
    "/api/v1/news/standards",
    "/api/v1/orchestration/phases",
    "/api/v1/orchestration/agents",
    "/api/v1/outlines/templates",
    "/api/v1/podcast/standards",
    "/api/v1/rep/standards",
)

MALFORMED_RAW_BODIES = (
    ("truncated_json", b"{bad json"),
    ("empty_body", b""),
    ("null_literal", b"null"),
    ("list_literal", b"[]"),
    ("int_literal", b"123"),
    ("str_literal", b'"not-an-object"'),
    ("empty_object", b"{}"),
    ("raw_null_byte", b'{"a": "\x00"}'),
    ("invalid_utf8", b'\xff\xfe{"url": "bad"}'),
)

MALFORMED_URLS = (
    "http://[::1",
    "https://[invalid]/page",
    "http://example.com:99999/path",
    "https://example.com:notaport/path",
    "https://example.com/ok\x00evil",
    "https://example.com/ok\r\nX-Injected: 1",
    "javascript:alert(1)",
    "   ",
)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-RFC-8259 JSON constant in response: {token}")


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


def _assert_no_500_or_leak(response: Any, allowed_statuses: tuple[int, ...] = (200, 400, 404, 422)) -> None:
    assert response.status_code < 500, (
        f"Unexpected HTTP {response.status_code} (server error): {response.text[:400]}"
    )
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected one of {allowed_statuses}): "
        f"{response.text[:400]}"
    )
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in response.text, f"Leaked marker {marker!r} in body: {response.text[:300]}"
    # Enforce strict RFC-8259 JSON (rejects NaN/Infinity in responses)
    json.loads(response.text, parse_constant=_reject_non_finite_constant)


class TestMalformedJsonAndWrongRootTypes:
    @pytest.mark.parametrize("endpoint", ALL_WAVE11_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_malformed_or_wrong_type_body_never_500s(
        self,
        client: TestClient,
        endpoint: str,
        case_name: str,
        raw_body: bytes,
    ) -> None:
        # Avoid launching real 10-phase live pipeline on `{}` — test empty_object on dry_run separately
        if endpoint == "/api/v1/orchestration/pipeline" and case_name == "empty_object":
            resp = client.post(endpoint, json={"dry_run": True})
            _assert_no_500_or_leak(resp, (200,))
            return

        resp = client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        # Endpoints with all-optional bodies may legitimately return 200 on empty/null/`{}`
        optional_body_ok = (
            (endpoint == "/api/v1/orchestration/phase/0" and case_name in ("empty_body", "null_literal", "empty_object"))
            or (endpoint == "/api/v1/rep/generate" and case_name == "empty_object")
        )
        allowed = (200, 400, 422) if optional_body_ok else (400, 422)
        _assert_no_500_or_leak(resp, allowed)


class TestNonFiniteFloatJsonFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            (
                "/api/v1/news/audit",
                '{"headline": "Breaking", "date_published": "2026-01-01T00:00:00Z", "lead_paragraph": "Lead", "body_text": "Body", "hero_image_width": NaN}',
            ),
            (
                "/api/v1/news/generate-schema",
                '{"headline": NaN, "description": "Desc", "date_published": "2026-01-01T00:00:00Z", "canonical_url": "https://example.com/news/1"}',
            ),
            (
                "/api/v1/news/generate-liveblog",
                '{"headline": "Live", "description": Infinity, "coverage_start_time": "2026-01-01T00:00:00Z", "canonical_url": "https://example.com/live"}',
            ),
            (
                "/api/v1/orchestration/phase/0",
                '{"task_data": {"score": NaN, "nested": {"limit": Infinity}}, "run_field_automations": false}',
            ),
            (
                "/api/v1/orchestration/pipeline",
                '{"dry_run": true, "images": [{"width": NaN}], "videos": [{"duration": -Infinity}]}',
            ),
            (
                "/api/v1/outlines/generate",
                '{"topic": "SEO", "primary_keyword": "seo", "target_word_count": Infinity}',
            ),
            (
                "/api/v1/outlines/score",
                '{"headings": ["H1: SEO"], "primary_keyword": NaN}',
            ),
            (
                "/api/v1/podcast/audit",
                '{"title": "Ep 1", "description": "Desc", "artwork_width": NaN}',
            ),
            (
                "/api/v1/podcast/audit",
                '{"title": "Ep 1", "description": "Desc", "transcript_segments": [{"start_time": NaN, "end_time": 10.0, "text": "Hi"}]}',
            ),
            (
                "/api/v1/podcast/rss-check",
                '{"rss_xml": "<rss></rss>", "artwork_width": Infinity}',
            ),
            (
                "/api/v1/podcast/generate-schema",
                '{"episode_title": "Ep 1", "episode_description": "Desc", "published_date": "2026-01-01", "audio_url": "https://example.com/a.mp3", "canonical_url": "https://example.com/ep1", "duration_seconds": Infinity}',
            ),
            (
                "/api/v1/podcast/generate-webvtt",
                '{"title": "Ep 1", "segments": [{"start_time": Infinity, "end_time": 10.0, "text": "Hi"}]}',
            ),
            (
                "/api/v1/rep/audit",
                '{"url": NaN}',
            ),
            (
                "/api/v1/rep/audit-batch",
                '{"pages": [{"url": Infinity}]}',
            ),
            (
                "/api/v1/rep/generate",
                '{"max_snippet": NaN, "max_video_preview": Infinity}',
            ),
        ],
    )
    def test_non_finite_floats_rejected_cleanly(
        self, client: TestClient, endpoint: str, raw_json: str
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_json.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        _assert_no_500_or_leak(resp, (400, 422))


class TestMalformedUrlFuzz:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_news_seo_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/news/audit",
            json={
                "headline": "Enterprise SEO Benchmarks Released for 2026",
                "date_published": "2026-01-15T10:00:00Z",
                "lead_paragraph": "A new benchmark report details search visibility gains.",
                "body_text": "Full editorial reporting with original sources and data.",
                "hero_image_url": bad_url,
                "original_sources": [bad_url],
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_schema = client.post(
            "/api/v1/news/generate-schema",
            json={
                "headline": "Enterprise SEO Benchmarks Released",
                "description": "Summary of 2026 search visibility benchmarks.",
                "date_published": "2026-01-15T10:00:00Z",
                "canonical_url": bad_url,
                "image_urls": [bad_url],
            },
        )
        _assert_no_500_or_leak(resp_schema, (200, 400, 422))

        resp_live = client.post(
            "/api/v1/news/generate-liveblog",
            json={
                "headline": "Live Search Summit Updates",
                "description": "Real-time coverage.",
                "coverage_start_time": "2026-01-15T10:00:00Z",
                "canonical_url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_live, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_orchestration_pipeline_dry_run_malformed_url_never_500s(
        self, client: TestClient, bad_url: str
    ) -> None:
        resp = client.post(
            "/api/v1/orchestration/pipeline",
            json={
                "target_url": bad_url,
                "focus_keyword": "technical seo",
                "competitor_urls": [bad_url],
                "phases": [0, 1],
                "dry_run": True,
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_podcast_seo_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/podcast/audit",
            json={
                "title": "Episode 1: Technical SEO",
                "description": "Deep dive into crawlability and indexation.",
                "canonical_url": bad_url,
                "artwork_url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_schema = client.post(
            "/api/v1/podcast/generate-schema",
            json={
                "episode_title": "Episode 1: Technical SEO",
                "episode_description": "Deep dive into crawlability.",
                "published_date": "2026-01-15",
                "audio_url": bad_url,
                "canonical_url": bad_url,
                "rss_feed_url": bad_url,
                "artwork_url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_schema, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_rep_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/rep/audit",
            json={
                "url": bad_url,
                "html_meta_robots": "index, follow",
                "x_robots_tag_headers": ["noindex"],
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_batch = client.post(
            "/api/v1/rep/audit-batch",
            json={"pages": [{"url": bad_url, "is_disallowed_in_robots_txt": True}]},
        )
        _assert_no_500_or_leak(resp_batch, (200, 400, 422))


class TestOversizedWrongTypesAndBoundaryFuzz:
    @pytest.mark.parametrize(
        "endpoint,payload",
        [
            # News SEO edge cases
            ("/api/v1/news/audit", {"headline": "", "date_published": "not-a-date", "lead_paragraph": "", "body_text": ""}),
            ("/api/v1/news/audit", {"headline": "H" * 30000, "date_published": "2026-01-01", "lead_paragraph": "L" * 10000, "body_text": "B" * 30000}),
            # Orchestration boundary cases
            ("/api/v1/orchestration/phase/-1", {"task_data": {}}),
            ("/api/v1/orchestration/phase/10", {"task_data": {}}),
            ("/api/v1/orchestration/phase/999", {"task_data": {}}),
            ("/api/v1/orchestration/pipeline", {"phases": [-1], "dry_run": True}),
            ("/api/v1/orchestration/pipeline", {"phases": [10], "dry_run": True}),
            ("/api/v1/orchestration/pipeline", {"phases": "bad", "dry_run": True}),
            # Outlines edge cases
            ("/api/v1/outlines/generate", {"topic": "", "primary_keyword": "", "target_word_count": -100}),
            ("/api/v1/outlines/generate", {"topic": "T" * 20000, "primary_keyword": "seo", "target_word_count": 500000}),
            ("/api/v1/outlines/score", {"headings": [], "primary_keyword": "seo"}),
            ("/api/v1/outlines/score", {"headings": ["", "   ", "H" * 10000], "primary_keyword": ""}),
            ("/api/v1/outlines/score", {"headings": "not-a-list", "primary_keyword": "seo"}),
            # Podcast RSS XML / XXE / malformed XML & WebVTT edge cases
            ("/api/v1/podcast/rss-check", {"rss_xml": ""}),
            ("/api/v1/podcast/rss-check", {"rss_xml": "<rss><unclosed>"}),
            ("/api/v1/podcast/rss-check", {"rss_xml": '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss>&xxe;</rss>'}),
            ("/api/v1/podcast/rss-check", {"rss_xml": "<rss>" + "<item/>" * 500 + "</rss>"}),
            ("/api/v1/podcast/generate-webvtt", {"title": "", "segments": []}),
            ("/api/v1/podcast/generate-webvtt", {"title": "Ep", "segments": "wrong-type"}),
            # REP edge cases
            ("/api/v1/rep/audit", {"url": "   "}),
            ("/api/v1/rep/audit-batch", {"pages": []}),
            ("/api/v1/rep/audit-batch", {"pages": "not-a-list"}),
            ("/api/v1/rep/generate", {"max_snippet": -999, "max_video_preview": -999}),
            ("/api/v1/rep/generate", {"format": "INVALID_FORMAT"}),
        ],
    )
    def test_oversized_empty_and_wrong_type_fields_never_500(
        self, client: TestClient, endpoint: str, payload: dict[str, Any]
    ) -> None:
        resp = client.post(endpoint, json=payload)
        _assert_no_500_or_leak(resp, (200, 400, 404, 422))

    def test_orchestration_non_integer_phase_id_returns_422(self, client: TestClient) -> None:
        resp = client.post("/api/v1/orchestration/phase/not-an-int", json={})
        _assert_no_500_or_leak(resp, (422,))


class TestGetEndpointsAndErrorSanitization:
    @pytest.mark.parametrize("endpoint", ALL_WAVE11_GET_ENDPOINTS)
    def test_get_endpoints_return_200_with_junk_query(
        self, client: TestClient, endpoint: str
    ) -> None:
        resp = client.get(endpoint, params={"junk": "x" * 2000, "bad": "\x00"})
        _assert_no_500_or_leak(resp, (200,))

    def test_internal_errors_never_leak_raw_exception_or_secrets(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        async def _async_boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        # Patch on classes (never on singleton instances) so monkeypatch teardown never
        # leaves bound methods in instance.__dict__ that would shadow patch.object() later.
        monkeypatch.setattr(EnterpriseNewsSEOEngine, "get_standards_catalog", _boom)
        monkeypatch.setattr(EnterpriseNewsSEOEngine, "audit_news_seo", _boom)
        monkeypatch.setattr(EnterpriseNewsSEOEngine, "generate_news_schema", _boom)
        monkeypatch.setattr(EnterpriseNewsSEOEngine, "generate_liveblog_schema", _boom)

        monkeypatch.setattr(EnterprisePodcastAudioSEOEngine, "get_standards", _boom)
        monkeypatch.setattr(EnterprisePodcastAudioSEOEngine, "audit_episode", _boom)
        monkeypatch.setattr(EnterprisePodcastAudioSEOEngine, "audit_rss_feed", _boom)

        monkeypatch.setattr(OutlineEngine, "get_templates", staticmethod(_boom))
        monkeypatch.setattr(RepEngine, "get_standards_catalog", staticmethod(_boom))

        class _BoomOrchestrator:
            async def execute_phase(self, *args: Any, **kwargs: Any) -> Any:
                return await _async_boom(*args, **kwargs)

        monkeypatch.setattr(orchestration_route, "_get_orchestrator", lambda: _BoomOrchestrator())

        for endpoint in (
            "/api/v1/news/standards",
            "/api/v1/outlines/templates",
            "/api/v1/podcast/standards",
            "/api/v1/rep/standards",
        ):
            resp = client.get(endpoint)
            assert resp.status_code == 500, f"Expected 500 for {endpoint}, got {resp.status_code}"
            for marker in TRACEBACK_AND_SECRET_MARKERS:
                assert marker not in resp.text, f"Leaked {marker!r} in {endpoint}: {resp.text}"
            assert isinstance(resp.json().get("detail"), str) and resp.json()["detail"]

        post_checks = [
            (
                "/api/v1/news/audit",
                {
                    "headline": "Enterprise SEO Benchmarks Released for 2026",
                    "date_published": "2026-01-01T00:00:00Z",
                    "lead_paragraph": "A comprehensive benchmark report details search visibility gains across industries.",
                    "body_text": "Full editorial reporting with original sources, verified data points, and expert analysis covering search visibility across 2026.",
                },
            ),
            (
                "/api/v1/news/generate-schema",
                {
                    "headline": "Enterprise SEO Benchmarks Released for 2026",
                    "description": "Comprehensive summary of 2026 search visibility benchmarks.",
                    "date_published": "2026-01-01T00:00:00Z",
                    "canonical_url": "https://example.com/news/benchmarks-2026",
                },
            ),
            (
                "/api/v1/news/generate-liveblog",
                {
                    "headline": "Live Search Summit Updates 2026",
                    "description": "Real-time editorial coverage of the Search Summit keynote.",
                    "coverage_start_time": "2026-01-01T00:00:00Z",
                    "canonical_url": "https://example.com/live/search-summit",
                },
            ),
            (
                "/api/v1/podcast/audit",
                {"title": "Episode 1: Technical SEO Foundations", "description": "Deep dive into crawlability, indexation, and structured data."},
            ),
            (
                "/api/v1/podcast/rss-check",
                {"rss_xml": "<rss version='2.0'><channel><title>SEO Show</title></channel></rss>"},
            ),
            (
                "/api/v1/orchestration/phase/0",
                {"task_data": {}, "run_field_automations": False},
            ),
        ]
        for endpoint, payload in post_checks:
            resp = client.post(endpoint, json=payload)
            assert resp.status_code == 500, f"Expected sanitized 500 for {endpoint}, got {resp.status_code}: {resp.text}"
            for marker in TRACEBACK_AND_SECRET_MARKERS:
                assert marker not in resp.text, f"Leaked {marker!r} in {endpoint}: {resp.text}"
            assert isinstance(resp.json().get("detail"), str) and resp.json()["detail"]
