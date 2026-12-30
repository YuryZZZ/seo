"""Malformed-input & fuzzing suite for Wave 2 Root API routes (TASK-226).

Fuzzes all 20 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/analytics.py`
  - `src/api/routes/backlinks.py`
  - `src/api/routes/content_creator.py`
  - `src/api/routes/paa.py`
  - `src/api/routes/serp_preview.py`

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) in top-level and nested numeric fields
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, whitespace)
  - Oversized payloads, extreme numeric boundaries, empty lists, and wrong nested types
  - Sanitized 500 error-detail guarantees (zero raw exception/secret/traceback leaks)

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.analytics_engine import EnterpriseAnalyticsEngine
from src.api.backlink_toxicity_engine import BacklinkToxicityEngine
from src.api.content_creator_engine import ContentCreatorEngine
from src.api.main import app as api_app
from src.api.routes import paa as paa_route
from src.api.routes import serp_preview as serp_preview_route
from src.middleware_security import RateLimitingMiddleware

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

ALL_WAVE2_POST_ENDPOINTS = (
    "/api/v1/analytics/audit",
    "/api/v1/analytics/anomalies",
    "/api/v1/analytics/geo-attribution",
    "/api/v1/backlinks/audit",
    "/api/v1/backlinks/generate-disavow",
    "/api/v1/content-creator/synthesize",
    "/api/v1/content-creator/audit-readability",
    "/api/v1/content-creator/generate-metadata",
    "/api/v1/paa/classify-intent",
    "/api/v1/paa/cluster",
    "/api/v1/paa/generate-faq-schema",
    "/api/v1/serp-preview/preview",
    "/api/v1/serp-preview/optimize-title",
    "/api/v1/serp-preview/pixel-width",
)

ALL_WAVE2_GET_STANDARDS_ENDPOINTS = (
    "/api/v1/analytics/standards",
    "/api/v1/backlinks/toxic-patterns",
    "/api/v1/content-creator/standards",
    "/api/v1/paa/standards",
    "/api/v1/serp-preview/standards",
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


def _assert_no_500_or_leak(response: Any, allowed_statuses: tuple[int, ...] = (200, 400, 422)) -> None:
    assert response.status_code < 500, (
        f"Unexpected HTTP {response.status_code} (server error): {response.text[:400]}"
    )
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected one of {allowed_statuses}): "
        f"{response.text[:400]}"
    )
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in response.text, f"Leaked marker {marker!r} in body: {response.text[:300]}"
    response.json()


class TestMalformedJsonAndWrongRootTypes:
    @pytest.mark.parametrize("endpoint", ALL_WAVE2_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_malformed_or_wrong_type_body_never_500s(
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
        _assert_no_500_or_leak(resp, (400, 422))


class TestNonFiniteFloatJsonFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            (
                "/api/v1/analytics/audit",
                '{"site_url": "https://example.com", "anomaly_sensitivity": NaN}',
            ),
            (
                "/api/v1/analytics/audit",
                '{"site_url": "https://example.com", "anomaly_sensitivity": Infinity}',
            ),
            (
                "/api/v1/analytics/audit",
                '{"site_url": "https://example.com", "records": [{"url": "https://example.com/a", "query": "seo", "clicks": 10, "impressions": 100, "ctr": NaN, "position": -Infinity}]}',
            ),
            (
                "/api/v1/analytics/anomalies",
                '{"metrics": [{"date": "2026-01-01", "value": NaN}], "sensitivity": 2.0}',
            ),
            (
                "/api/v1/analytics/anomalies",
                '{"metrics": [{"date": "2026-01-01", "value": 10.0}], "sensitivity": Infinity}',
            ),
            (
                "/api/v1/analytics/geo-attribution",
                '{"referrals": [{"referrer_url": "https://perplexity.ai/", "landing_page": "https://example.com/", "sessions": 5, "engagement_rate": NaN}]}',
            ),
            (
                "/api/v1/backlinks/audit",
                '{"domain": "example.com", "backlinks": [{"source_url": "https://a.example.org/", "target_url": "https://example.com/", "anchor_text": "home", "domain_authority": NaN}]}',
            ),
            (
                "/api/v1/backlinks/audit",
                '{"domain": "example.com", "spam_score_threshold": Infinity}',
            ),
            (
                "/api/v1/backlinks/generate-disavow",
                '{"domain": NaN, "disavow_domains": ["spam.xyz"]}',
            ),
            (
                "/api/v1/content-creator/synthesize",
                '{"primary_keyword": "seo guide", "target_word_count": Infinity}',
            ),
            (
                "/api/v1/content-creator/audit-readability",
                '{"content": NaN}',
            ),
            (
                "/api/v1/content-creator/generate-metadata",
                '{"primary_keyword": "seo", "brand_name": Infinity}',
            ),
            (
                "/api/v1/paa/classify-intent",
                '{"query": NaN}',
            ),
            (
                "/api/v1/paa/cluster",
                '{"query": "seo", "questions": [{"question": "What is SEO?"}], "similarity_threshold": NaN}',
            ),
            (
                "/api/v1/paa/cluster",
                '{"query": "seo", "questions": [{"question": "What is SEO?"}], "similarity_threshold": Infinity}',
            ),
            (
                "/api/v1/paa/generate-faq-schema",
                '{"questions": [{"question": "Q?", "answer": -Infinity}]}',
            ),
            (
                "/api/v1/serp-preview/preview",
                '{"title": "SEO Guide", "url": "https://example.com/", "rich_snippet": {"rating_value": NaN}}',
            ),
            (
                "/api/v1/serp-preview/optimize-title",
                '{"title": "SEO Guide", "target_pixel_limit": Infinity}',
            ),
            (
                "/api/v1/serp-preview/pixel-width",
                '{"text": "Hello", "font_size": NaN}',
            ),
            (
                "/api/v1/serp-preview/pixel-width",
                '{"text": "Hello", "font_size": Infinity}',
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
    def test_analytics_get_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        # Deliberately omit webhook_url to guarantee zero outbound network calls.
        resp = client.get("/api/v1/analytics", params={"url": bad_url})
        _assert_no_500_or_leak(resp, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_analytics_audit_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/analytics/audit",
            json={
                "site_url": bad_url,
                "records": [
                    {
                        "url": bad_url,
                        "query": "technical seo",
                        "clicks": 50,
                        "impressions": 1000,
                        "ctr": 0.05,
                        "position": 4.0,
                    }
                ],
                "referral_records": [
                    {
                        "referrer_url": bad_url,
                        "landing_page": bad_url,
                        "sessions": 10,
                    }
                ],
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_analytics_geo_attribution_malformed_url_never_500s(
        self, client: TestClient, bad_url: str
    ) -> None:
        resp = client.post(
            "/api/v1/analytics/geo-attribution",
            json={
                "referrals": [
                    {
                        "referrer_url": bad_url,
                        "landing_page": bad_url,
                        "sessions": 12,
                    }
                ],
                "total_organic_sessions": 0,
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_backlinks_audit_and_disavow_malformed_url_never_500s(
        self, client: TestClient, bad_url: str
    ) -> None:
        resp_audit = client.post(
            "/api/v1/backlinks/audit",
            json={
                "domain": "example.com",
                "backlinks": [
                    {
                        "source_url": bad_url,
                        "target_url": bad_url,
                        "anchor_text": "click here",
                    }
                ],
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_disavow = client.post(
            "/api/v1/backlinks/generate-disavow",
            json={
                "domain": "example.com",
                "disavow_domains": [bad_url],
                "disavow_urls": [bad_url],
            },
        )
        _assert_no_500_or_leak(resp_disavow, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_serp_preview_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/serp-preview/preview",
            json={
                "title": "Enterprise Technical SEO Guide",
                "description": "Comprehensive technical SEO reference.",
                "url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))


class TestOversizedWrongTypesAndBoundaryFuzz:
    @pytest.mark.parametrize(
        "endpoint,payload",
        [
            # Analytics edge cases
            ("/api/v1/analytics/audit", {"site_url": "   "}),
            ("/api/v1/analytics/audit", {"site_url": "https://example.com", "records": "wrong-type"}),
            ("/api/v1/analytics/audit", {"site_url": "https://example.com", "anomaly_sensitivity": 0.0}),
            ("/api/v1/analytics/audit", {"site_url": "https://example.com", "anomaly_sensitivity": -5.0}),
            ("/api/v1/analytics/anomalies", {"metrics": []}),
            ("/api/v1/analytics/anomalies", {"metrics": "not-a-list"}),
            ("/api/v1/analytics/geo-attribution", {"referrals": []}),
            ("/api/v1/analytics/geo-attribution", {"referrals": 999}),
            # Backlinks edge cases
            ("/api/v1/backlinks/audit", {"domain": "   ", "backlinks": []}),
            ("/api/v1/backlinks/audit", {"domain": "example.com", "backlinks": "not-a-list"}),
            ("/api/v1/backlinks/audit", {"domain": "a" * 50000, "backlinks": []}),
            ("/api/v1/backlinks/generate-disavow", {"domain": "   ", "disavow_domains": ["spam.xyz"]}),
            ("/api/v1/backlinks/generate-disavow", {"domain": "example.com", "disavow_domains": [], "disavow_urls": []}),
            # Content creator edge cases (exact schema field names)
            ("/api/v1/content-creator/synthesize", {"primary_keyword": "", "target_word_count": 0}),
            ("/api/v1/content-creator/synthesize", {"primary_keyword": "   ", "target_word_count": -500}),
            ("/api/v1/content-creator/synthesize", {"primary_keyword": "k" * 50000, "secondary_keywords": "wrong"}),
            ("/api/v1/content-creator/synthesize", {"primary_keyword": "seo guide", "target_word_count": 500000}),
            ("/api/v1/content-creator/audit-readability", {"content": ""}),
            ("/api/v1/content-creator/audit-readability", {"content": "   "}),
            ("/api/v1/content-creator/audit-readability", {"content": "!!! ??? ..."}),
            ("/api/v1/content-creator/audit-readability", {"content": "word " * 15000}),
            ("/api/v1/content-creator/generate-metadata", {"primary_keyword": ""}),
            ("/api/v1/content-creator/generate-metadata", {"primary_keyword": "   "}),
            ("/api/v1/content-creator/generate-metadata", {"primary_keyword": "seo " * 5000}),
            # PAA edge cases (exact schema field names)
            ("/api/v1/paa/classify-intent", {"query": ""}),
            ("/api/v1/paa/classify-intent", {"query": "   "}),
            ("/api/v1/paa/classify-intent", {"query": "how to " * 5000}),
            ("/api/v1/paa/cluster", {"query": "seo", "questions": []}),
            ("/api/v1/paa/cluster", {"query": "", "questions": [{"question": "   "}]}),
            ("/api/v1/paa/cluster", {"query": "seo", "questions": 12345}),
            ("/api/v1/paa/cluster", {"query": "seo", "questions": [{"question": "What is SEO?"}], "similarity_threshold": -1.0}),
            ("/api/v1/paa/cluster", {"query": "seo", "questions": [{"question": "What is SEO?"}], "similarity_threshold": 99.0}),
            ("/api/v1/paa/generate-faq-schema", {"questions": []}),
            ("/api/v1/paa/generate-faq-schema", {"questions": ["not-a-dict"]}),
            ("/api/v1/paa/generate-faq-schema", {"questions": [{"question": "", "answer": ""}]}),
            ("/api/v1/paa/generate-faq-schema", {"questions": [{"question": "<script>alert(1)</script>", "answer": "safe"}], "schema_type": "InvalidType"}),
            # SERP preview edge cases (exact schema field names)
            ("/api/v1/serp-preview/preview", {"title": "   ", "url": "https://example.com/"}),
            ("/api/v1/serp-preview/preview", {"title": "T" * 50000, "url": "https://example.com/", "description": "D" * 50000}),
            ("/api/v1/serp-preview/optimize-title", {"title": "   "}),
            ("/api/v1/serp-preview/optimize-title", {"title": "Best SEO Guide " * 2000}),
            ("/api/v1/serp-preview/optimize-title", {"title": "Best SEO Guide", "target_pixel_limit": 0.0}),
            ("/api/v1/serp-preview/optimize-title", {"title": "Best SEO Guide", "target_pixel_limit": -100.0}),
            ("/api/v1/serp-preview/pixel-width", {"text": ""}),
            ("/api/v1/serp-preview/pixel-width", {"text": "Hello", "font_size": 0}),
            ("/api/v1/serp-preview/pixel-width", {"text": "Hello", "font_size": -20}),
            ("/api/v1/serp-preview/pixel-width", {"text": "W" * 50000, "font_size": 20}),
        ],
    )
    def test_oversized_empty_and_wrong_type_fields_never_500(
        self, client: TestClient, endpoint: str, payload: dict[str, Any]
    ) -> None:
        resp = client.post(endpoint, json=payload)
        _assert_no_500_or_leak(resp, (200, 400, 422))


class TestGetEndpointsAndErrorSanitization:
    @pytest.mark.parametrize("endpoint", ALL_WAVE2_GET_STANDARDS_ENDPOINTS)
    def test_standards_get_endpoints_return_200_with_extra_junk_query(
        self, client: TestClient, endpoint: str
    ) -> None:
        resp = client.get(endpoint, params={"junk": "x" * 2000, "bad": "\x00"})
        _assert_no_500_or_leak(resp, (200,))

    def test_analytics_get_missing_url_returns_422(self, client: TestClient) -> None:
        resp = client.get("/api/v1/analytics")
        _assert_no_500_or_leak(resp, (422,))

    def test_internal_errors_never_leak_raw_exception_or_secrets(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        monkeypatch.setattr(EnterpriseAnalyticsEngine, "get_analytics_standards", staticmethod(_boom))
        monkeypatch.setattr(BacklinkToxicityEngine, "get_catalog", staticmethod(_boom))
        monkeypatch.setattr(ContentCreatorEngine, "get_standards", staticmethod(_boom))
        monkeypatch.setattr(paa_route.engine, "get_standards", _boom)
        monkeypatch.setattr(serp_preview_route.engine, "get_standards_catalog", _boom)

        for endpoint in ALL_WAVE2_GET_STANDARDS_ENDPOINTS:
            resp = client.get(endpoint)
            assert resp.status_code == 500, f"Expected 500 for {endpoint}, got {resp.status_code}"
            for marker in TRACEBACK_AND_SECRET_MARKERS:
                assert marker not in resp.text, f"Leaked {marker!r} in 500 from {endpoint}: {resp.text}"
            body = resp.json()
            assert isinstance(body.get("detail"), str) and body["detail"]
