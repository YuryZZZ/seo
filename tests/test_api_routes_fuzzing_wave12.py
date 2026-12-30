"""Malformed-input & fuzzing regression suite for Root API Routes Wave 12 (TASK-250).

Fuzzes all 21 mounted endpoints (17 POST incl. 2 robots aliases + 4 GET) across the
final 5 Wave 12 route modules via `TestClient(api_app, raise_server_exceptions=False)`:
  1. `src/api/routes/serp_volatility.py` (`/api/v1/serp-volatility/{analyze,thresholds}`)
  2. `src/api/routes/sitemaps.py`        (`/api/v1/sitemaps/generate`, `/api/v1/robots/{generate,test}`, `/api/v1/sitemaps/robots/{generate,test}`)
  3. `src/api/routes/validation.py`      (`/api/v1/validation/{audit,gate/{gate_id},standards}`)
  4. `src/api/routes/visual_search.py`   (`/api/v1/visual-search/{audit,generate-schema,multi-search-variations,align-context,standards}`)
  5. `src/api/routes/voice_search.py`    (`/api/v1/voice-search/{audit,optimize-answer,generate-schema,generate-ssml,expand-queries,standards}`)

Covers:
  - Malformed raw bodies (truncated JSON, empty body, wrong root JSON types, raw null bytes, invalid UTF-8)
  - Non-finite floats (`NaN`, `Infinity`, `-Infinity`) + strict RFC-8259 response parsing
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, `javascript:`, whitespace)
  - Oversized payloads (50KB content/XML/alt text), empty/whitespace inputs, and wrong nested types
  - GET endpoints with junk query parameters
  - Sanitized 500 & secret-redacted 400 error-detail guarantees across all 5 route modules

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.middleware_security import RateLimitingMiddleware

TRACEBACK_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "ValueError:",
    "KeyError:",
    "SECRET_BOOM_WAVE12",
    "hunter2",
)

ALL_WAVE12_POST_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/serp-volatility/analyze",
    "/api/v1/sitemaps/generate",
    "/api/v1/robots/generate",
    "/api/v1/sitemaps/robots/generate",
    "/api/v1/robots/test",
    "/api/v1/sitemaps/robots/test",
    "/api/v1/validation/audit",
    "/api/v1/validation/gate/helpful_content",
    "/api/v1/visual-search/audit",
    "/api/v1/visual-search/generate-schema",
    "/api/v1/visual-search/multi-search-variations",
    "/api/v1/visual-search/align-context",
    "/api/v1/voice-search/audit",
    "/api/v1/voice-search/optimize-answer",
    "/api/v1/voice-search/generate-schema",
    "/api/v1/voice-search/generate-ssml",
    "/api/v1/voice-search/expand-queries",
)

ALL_WAVE12_GET_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/serp-volatility/thresholds",
    "/api/v1/validation/standards",
    "/api/v1/visual-search/standards",
    "/api/v1/voice-search/standards",
)

MALFORMED_RAW_BODIES: tuple[tuple[str, bytes], ...] = (
    ("truncated_json", b"{bad json"),
    ("empty_body", b""),
    ("null_literal", b"null"),
    ("list_literal", b"[]"),
    ("int_literal", b"42"),
    ("str_literal", b'"not-an-object"'),
    ("raw_null_byte", b'{"url": "\x00"}'),
    ("invalid_utf8", b'\xff\xfe{"url": "https://example.com"}'),
)

MALFORMED_URLS: tuple[str, ...] = (
    "http://[::1",
    "https://example.com:99999/path",
    "https://example.com:abc/path",
    "https://example.com/\x00null",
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


def _reject_non_finite_constant(token: str) -> None:
    raise ValueError(f"Non-finite JSON constant in response: {token}")


def _assert_safe_json_response(response: Any, allowed_statuses: tuple[int, ...]) -> Any:
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected {allowed_statuses}): {response.text[:300]}"
    )
    assert response.status_code < 500, f"Unexpected 5xx response: {response.text[:300]}"
    for marker in TRACEBACK_MARKERS:
        assert marker not in response.text, f"Leaked marker {marker!r} in response: {response.text[:300]}"
    return json.loads(response.text, parse_constant=_reject_non_finite_constant)


class TestWave12MalformedRawBodies:
    @pytest.mark.parametrize("endpoint", ALL_WAVE12_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_malformed_raw_body_never_500s(
        self,
        client: TestClient,
        endpoint: str,
        case_name: str,
        raw_body: bytes,
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        _assert_safe_json_response(resp, (400, 422))


class TestWave12NonFiniteFloatFuzz:
    @pytest.mark.parametrize(
        "case_name,endpoint,raw_json",
        [
            (
                "serp_vol_z_score_nan",
                "/api/v1/serp-volatility/analyze",
                '{"domain":"example.com","snapshots":[{"keyword":"seo","url":"https://example.com/a",'
                '"previous_rank":1,"current_rank":10}],"z_score_threshold":NaN}',
            ),
            (
                "serp_vol_z_score_inf",
                "/api/v1/serp-volatility/analyze",
                '{"domain":"example.com","snapshots":[{"keyword":"seo","url":"https://example.com/a",'
                '"previous_rank":1,"current_rank":10}],"z_score_threshold":Infinity}',
            ),
            (
                "serp_vol_z_score_neg_inf",
                "/api/v1/serp-volatility/analyze",
                '{"domain":"example.com","snapshots":[{"keyword":"seo","url":"https://example.com/a",'
                '"previous_rank":1,"current_rank":10}],"z_score_threshold":-Infinity}',
            ),
            (
                "sitemaps_priority_nan",
                "/api/v1/sitemaps/generate",
                '{"entries":[{"loc":"https://example.com/a","priority":NaN}]}',
            ),
            (
                "sitemaps_priority_inf",
                "/api/v1/sitemaps/generate",
                '{"entries":[{"loc":"https://example.com/a","priority":Infinity}]}',
            ),
            (
                "sitemaps_partition_limit_inf",
                "/api/v1/sitemaps/generate",
                '{"entries":[{"loc":"https://example.com/a"}],"partition_limit":Infinity}',
            ),
            (
                "validation_content_nan",
                "/api/v1/validation/audit",
                '{"content":NaN}',
            ),
            (
                "validation_gate_content_inf",
                "/api/v1/validation/gate/helpful_content",
                '{"content":Infinity}',
            ),
            (
                "visual_audit_width_nan",
                "/api/v1/visual-search/audit",
                '{"image_url":"https://example.com/a.webp","image_width":NaN,"image_height":800}',
            ),
            (
                "visual_schema_height_inf",
                "/api/v1/visual-search/generate-schema",
                '{"content_url":"https://example.com/a.webp","name":"Hero","width":1200,"height":Infinity}',
            ),
            (
                "voice_answer_max_words_nan",
                "/api/v1/voice-search/optimize-answer",
                '{"content":"Hello world.","question":"What?","max_words":NaN}',
            ),
            (
                "voice_ssml_break_inf",
                "/api/v1/voice-search/generate-ssml",
                '{"text":"Hello world.","break_time_ms":Infinity}',
            ),
        ],
    )
    def test_non_finite_floats_return_clean_422(
        self,
        client: TestClient,
        case_name: str,
        endpoint: str,
        raw_json: str,
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_json.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        data = _assert_safe_json_response(resp, (422,))
        assert "detail" in data


class TestWave12MalformedUrlsAndDomainEdgeCases:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_serp_volatility_and_sitemaps_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/serp-volatility/analyze",
            json={
                "domain": bad_url,
                "snapshots": [{"keyword": "seo", "url": bad_url, "previous_rank": 1, "current_rank": 5}],
            },
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/sitemaps/generate",
            json={"entries": [{"loc": bad_url}], "base_sitemap_url": bad_url},
        )
        _assert_safe_json_response(r2, (200, 400, 422))

        r3 = client.post(
            "/api/v1/robots/generate",
            json={"rules": [{"user_agent": "*", "allow": ["/"]}], "sitemaps": [bad_url], "host": bad_url},
        )
        _assert_safe_json_response(r3, (200, 400, 422))

        r4 = client.post(
            "/api/v1/robots/test",
            json={"robots_txt": "User-agent: *\nDisallow: /private", "user_agent": "Googlebot", "path": bad_url},
        )
        _assert_safe_json_response(r4, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_validation_visual_and_voice_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/validation/audit",
            json={
                "content": "<h1>Title</h1><p>Valid SEO article paragraph with details.</p>",
                "target_url": bad_url,
                "canonical_url": bad_url,
            },
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/visual-search/audit",
            json={"image_url": bad_url, "license_url": bad_url, "image_width": 1200, "image_height": 800},
        )
        _assert_safe_json_response(r2, (200, 400, 422))

        r3 = client.post(
            "/api/v1/visual-search/generate-schema",
            json={
                "content_url": bad_url,
                "name": "Sample",
                "thumbnail_url": bad_url,
                "license_url": bad_url,
                "acquire_license_page": bad_url,
            },
        )
        _assert_safe_json_response(r3, (200, 400, 422))

        r4 = client.post(
            "/api/v1/voice-search/generate-schema",
            json={"url": bad_url, "page_title": "Voice Guide"},
        )
        _assert_safe_json_response(r4, (200, 400, 422))

    def test_oversized_empty_and_wrong_nested_types(self, client: TestClient) -> None:
        big_str = "word " * 10_000
        cases = [
            ("/api/v1/serp-volatility/analyze", {"domain": "   ", "snapshots": []}, (400, 422)),
            ("/api/v1/serp-volatility/analyze", {"domain": "ex.com", "snapshots": []}, (400, 422)),
            ("/api/v1/sitemaps/generate", {"entries": []}, (200, 400, 422)),
            ("/api/v1/robots/test", {"robots_txt": big_str, "user_agent": "*", "path": "/a"}, (200, 400, 422)),
            ("/api/v1/validation/audit", {"content": big_str}, (200, 400, 422)),
            ("/api/v1/validation/gate/nonexistent_gate_xyz", {"content": "hello"}, (404, 422)),
            ("/api/v1/visual-search/audit", {"image_url": "https://ex.com/a.webp", "surrounding_text": big_str}, (200, 400, 422)),
            ("/api/v1/visual-search/multi-search-variations", {"primary_entity": big_str[:2000], "attributes": {}}, (200, 400, 422)),
            ("/api/v1/visual-search/align-context", {"filename": "", "alt_text": big_str[:5000], "caption": ""}, (200, 400, 422)),
            ("/api/v1/voice-search/audit", {"content": big_str}, (200, 400, 422)),
            ("/api/v1/voice-search/optimize-answer", {"content": big_str, "question": "What?"}, (200, 400, 422)),
            ("/api/v1/voice-search/generate-ssml", {"text": big_str[:5000], "speaking_rate": "medium"}, (200, 400, 422)),
            ("/api/v1/voice-search/expand-queries", {"keyword": ""}, (200, 400, 422)),
        ]
        for endpoint, payload, allowed in cases:
            resp = client.post(endpoint, json=payload)
            _assert_safe_json_response(resp, allowed)

    @pytest.mark.parametrize("endpoint", ALL_WAVE12_GET_ENDPOINTS)
    def test_get_endpoints_tolerate_junk_query_params(self, client: TestClient, endpoint: str) -> None:
        resp = client.get(f"{endpoint}?junk=1&x=%00&foo=NaN")
        _assert_safe_json_response(resp, (200,))


class TestWave12SanitizedErrors:
    def test_internal_exceptions_and_secrets_never_leak_across_all_five_modules(
        self,
        client: TestClient,
    ) -> None:
        secret_boom = RuntimeError("SECRET_BOOM_WAVE12: postgres://admin:hunter2@db/prod")

        with patch("src.api.routes.serp_volatility.SerpVolatilityEngine.get_thresholds", side_effect=secret_boom):
            r = client.get("/api/v1/serp-volatility/thresholds")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.sitemaps.SitemapEngine.partition_sitemap", side_effect=secret_boom):
            r = client.post("/api/v1/sitemaps/generate", json={"entries": [{"loc": "https://example.com/a"}]})
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.validation._engine.get_standards", side_effect=secret_boom):
            r = client.get("/api/v1/validation/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.visual_search._engine.audit_visual_search", side_effect=secret_boom):
            r = client.post(
                "/api/v1/visual-search/audit",
                json={"image_url": "https://example.com/a.webp", "image_width": 1200, "image_height": 800},
            )
            assert r.status_code == 400
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.visual_search._engine.get_standards_catalog", side_effect=secret_boom):
            r = client.get("/api/v1/visual-search/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch(
            "src.api.routes.voice_search.EnterpriseVoiceSearchEngine.audit_voice_readiness",
            side_effect=secret_boom,
        ):
            r = client.post("/api/v1/voice-search/audit", json={"content": "Hello voice world."})
            assert r.status_code == 400
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text

        with patch(
            "src.api.routes.voice_search.EnterpriseVoiceSearchEngine.get_standards",
            side_effect=secret_boom,
        ):
            r = client.get("/api/v1/voice-search/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE12" not in r.text and "hunter2" not in r.text
