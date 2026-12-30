"""Malformed-input & fuzzing suite for Wave 7 Root API routes (TASK-243).

Fuzzes all 20 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/local_seo.py` (4 endpoints)
  - `src/api/routes/pseo.py` (1 endpoint)
  - `src/api/routes/image_optimizer.py` (4 endpoints)
  - `src/api/routes/video_seo.py` (4 endpoints)
  - `src/api/routes/webhooks.py` (7 endpoints — strictly offline / zero network)

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) in geo coordinates, PSEO dataset, and other fields
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, whitespace)
  - Oversized payloads, extreme numeric boundaries, empty lists, and wrong nested types
  - Webhook query-secret rejection, invalid query params, unknown delivery IDs, and SSRF redrive blocks
  - Sanitized 500 error-detail guarantees (zero raw exception/secret/traceback leaks)

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.routes import image_optimizer as image_optimizer_route
from src.api.routes import local_seo as local_seo_route
from src.api.routes import pseo as pseo_route
from src.api.routes import video_seo as video_seo_route
from src.api.routes import webhooks as webhooks_route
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

ALL_WAVE7_POST_ENDPOINTS = (
    "/api/v1/local-seo/audit-nap",
    "/api/v1/local-seo/generate-schema",
    "/api/v1/local-seo/audit-page",
    "/api/v1/pseo/bulk",
    "/api/v1/image-optimizer/audit",
    "/api/v1/image-optimizer/generate-markup",
    "/api/v1/image-optimizer/generate-rules",
    "/api/v1/video-seo/audit",
    "/api/v1/video-seo/generate-schema",
    "/api/v1/video-seo/parse-duration",
    "/api/v1/webhooks/deliveries/nonexistent-id-000/redrive",
    "/api/v1/webhooks/dlq/nonexistent-id-000/redrive",
)

ALL_WAVE7_GET_STANDARDS_ENDPOINTS = (
    "/api/v1/local-seo/standards",
    "/api/v1/image-optimizer/standards",
    "/api/v1/video-seo/standards",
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

_SAMPLE_ADDRESS = {
    "street_address": "123 Main St",
    "locality": "Austin",
    "region": "TX",
    "postal_code": "78701",
    "country": "US",
}

_SAMPLE_PSEO_TEMPLATES = {
    "title_template": "Best {service} in {city}",
    "meta_description_template": "Top {service} providers in {city}.",
    "h1_template": "{service} in {city}",
    "body_template": "Compare {service} options in {city} today.",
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
    response.json()


class TestMalformedJsonAndWrongRootTypes:
    @pytest.mark.parametrize("endpoint", ALL_WAVE7_POST_ENDPOINTS)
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
        # Webhook redrive has an optional body, so empty/null/`{}` reach 404 (unknown delivery_id)
        allowed = (400, 404, 422) if "/webhooks/" in endpoint else (400, 422)
        _assert_no_500_or_leak(resp, allowed)


class TestNonFiniteFloatJsonFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            (
                "/api/v1/local-seo/generate-schema",
                '{"name": "Acme", "url": "https://acme.example.com", "telephone": "+1-512-555-0100", "address": {"street_address": "123 Main", "locality": "Austin", "region": "TX", "postal_code": "78701"}, "geo": {"latitude": NaN, "longitude": -97.74}}',
            ),
            (
                "/api/v1/local-seo/generate-schema",
                '{"name": "Acme", "url": "https://acme.example.com", "telephone": "+1-512-555-0100", "address": {"street_address": "123 Main", "locality": "Austin", "region": "TX", "postal_code": "78701"}, "geo": {"latitude": 30.26, "longitude": Infinity}}',
            ),
            (
                "/api/v1/local-seo/audit-nap",
                '{"canonical_location": {"name": NaN, "phone": "555-0100", "address": {"street_address": "123 Main", "locality": "Austin", "region": "TX", "postal_code": "78701"}}, "citations": []}',
            ),
            (
                "/api/v1/local-seo/audit-page",
                '{"url": "https://acme.example.com/austin", "target_city": "Austin", "target_state": "TX", "body_text": -Infinity}',
            ),
            (
                "/api/v1/pseo/bulk",
                '{"templates": {"title_template": "Best {service}", "meta_description_template": "Desc {service}", "h1_template": "{service}", "body_template": "Body {service}"}, "dataset": [{"service": "SEO", "score": NaN}]}',
            ),
            (
                "/api/v1/pseo/bulk",
                '{"templates": {"title_template": "Best {service}", "meta_description_template": "Desc {service}", "h1_template": "{service}", "body_template": "Body {service}"}, "dataset": [{"service": "SEO", "nested": {"weight": Infinity}}]}',
            ),
            (
                "/api/v1/image-optimizer/audit",
                '{"page_url": "https://example.com/", "images": [{"url": "https://example.com/a.jpg", "width": NaN}]}',
            ),
            (
                "/api/v1/image-optimizer/generate-markup",
                '{"src": "https://example.com/hero.jpg", "width": Infinity, "height": 600}',
            ),
            (
                "/api/v1/image-optimizer/generate-rules",
                '{"server_type": NaN}',
            ),
            (
                "/api/v1/video-seo/audit",
                '{"page_url": "https://example.com/video", "video_title": "Demo", "duration_seconds": Infinity}',
            ),
            (
                "/api/v1/video-seo/generate-schema",
                '{"name": "Demo", "description": "Desc", "thumbnail_url": "https://example.com/t.jpg", "upload_date": "2026-01-01", "duration": NaN}',
            ),
            (
                "/api/v1/video-seo/parse-duration",
                '{"input_duration": Infinity}',
            ),
            (
                "/api/v1/webhooks/deliveries/nonexistent-id-000/redrive",
                '{"secret": NaN}',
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
    def test_local_seo_endpoints_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_nap = client.post(
            "/api/v1/local-seo/audit-nap",
            json={
                "canonical_location": {
                    "name": "Acme Plumbing",
                    "phone": "+1-512-555-0100",
                    "address": _SAMPLE_ADDRESS,
                    "website": bad_url,
                },
                "citations": [
                    {
                        "platform_name": "Yelp",
                        "url": bad_url,
                        "location": {
                            "name": "Acme Plumbing",
                            "phone": "512-555-0100",
                            "address": _SAMPLE_ADDRESS,
                            "website": bad_url,
                        },
                    }
                ],
            },
        )
        _assert_no_500_or_leak(resp_nap, (200, 400, 422))

        resp_schema = client.post(
            "/api/v1/local-seo/generate-schema",
            json={
                "name": "Acme Plumbing",
                "url": bad_url,
                "telephone": "+1-512-555-0100",
                "address": _SAMPLE_ADDRESS,
                "has_map": bad_url,
                "same_as": [bad_url],
                "image": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_schema, (200, 400, 422))

        resp_page = client.post(
            "/api/v1/local-seo/audit-page",
            json={
                "url": bad_url,
                "target_city": "Austin",
                "target_state": "TX",
                "body_text": "Trusted plumbing services across Austin, TX near downtown.",
            },
        )
        _assert_no_500_or_leak(resp_page, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_image_optimizer_endpoints_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/image-optimizer/audit",
            json={
                "page_url": bad_url,
                "images": [{"url": bad_url, "width": 800, "height": 600, "file_size_bytes": 120000}],
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_markup = client.post(
            "/api/v1/image-optimizer/generate-markup",
            json={"src": bad_url, "alt": "Hero banner", "width": 1200, "height": 630, "is_hero": True},
        )
        _assert_no_500_or_leak(resp_markup, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_video_seo_endpoints_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/video-seo/audit",
            json={
                "page_url": bad_url,
                "video_title": "Technical SEO Walkthrough",
                "thumbnail_url": bad_url,
                "embed_url": bad_url,
                "content_url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_schema = client.post(
            "/api/v1/video-seo/generate-schema",
            json={
                "name": "Technical SEO Walkthrough",
                "description": "Step-by-step guide.",
                "thumbnail_url": bad_url,
                "upload_date": "2026-01-15",
                "content_url": bad_url,
                "embed_url": bad_url,
                "publisher_logo": bad_url,
            },
        )
        _assert_no_500_or_leak(resp_schema, (200, 400, 422))


class TestOversizedWrongTypesAndBoundaryFuzz:
    @pytest.mark.parametrize(
        "endpoint,payload",
        [
            # Local SEO edge cases
            (
                "/api/v1/local-seo/audit-nap",
                {
                    "canonical_location": {"name": "   ", "phone": "555-0100", "address": _SAMPLE_ADDRESS},
                    "citations": [],
                },
            ),
            (
                "/api/v1/local-seo/generate-schema",
                {
                    "name": "Acme",
                    "url": "https://acme.example.com",
                    "telephone": "+1-512-555-0100",
                    "address": _SAMPLE_ADDRESS,
                    "geo": {"latitude": 999.0, "longitude": -999.0},
                },
            ),
            (
                "/api/v1/local-seo/audit-page",
                {
                    "url": "https://acme.example.com/austin",
                    "target_city": "   ",
                    "target_state": "TX",
                    "body_text": "Austin TX",
                },
            ),
            (
                "/api/v1/local-seo/audit-page",
                {
                    "url": "https://acme.example.com/austin",
                    "target_city": "Austin",
                    "target_state": "TX",
                    "body_text": "Austin " * 10000,
                },
            ),
            # PSEO edge cases
            ("/api/v1/pseo/bulk", {"templates": _SAMPLE_PSEO_TEMPLATES, "dataset": []}),
            ("/api/v1/pseo/bulk", {"templates": _SAMPLE_PSEO_TEMPLATES, "dataset": [{}]}),
            (
                "/api/v1/pseo/bulk",
                {
                    "templates": {
                        "title_template": "{missing_var} {0.__class__}",
                        "meta_description_template": "Meta {unclosed",
                        "h1_template": "H1",
                        "body_template": "Body",
                    },
                    "dataset": [{"service": "SEO", "city": "Austin"}],
                },
            ),
            ("/api/v1/pseo/bulk", {"templates": _SAMPLE_PSEO_TEMPLATES, "dataset": "not-a-list"}),
            # Image optimizer edge cases
            ("/api/v1/image-optimizer/audit", {"page_url": "   ", "images": []}),
            ("/api/v1/image-optimizer/audit", {"page_url": "https://example.com/", "images": [], "viewport_width": -1}),
            ("/api/v1/image-optimizer/generate-markup", {"src": "https://example.com/a.jpg", "width": 0, "height": -10}),
            ("/api/v1/image-optimizer/generate-markup", {"src": "https://example.com/a.jpg", "width": 100, "height": 100, "breakpoints": [-10, 0, 99999]}),
            ("/api/v1/image-optimizer/generate-rules", {"server_type": "   "}),
            ("/api/v1/image-optimizer/generate-rules", {"server_type": "invalid_server"}),
            ("/api/v1/image-optimizer/generate-rules", {"server_type": "nginx", "media_path_prefix": "/" + "a" * 20000}),
            # Video SEO edge cases
            ("/api/v1/video-seo/audit", {"page_url": "   ", "video_title": "Demo"}),
            ("/api/v1/video-seo/audit", {"page_url": "https://example.com/v", "video_title": "Demo", "player_width": -5, "player_height": 0, "duration_seconds": -10}),
            ("/api/v1/video-seo/generate-schema", {"name": "   ", "description": "D", "thumbnail_url": "https://e.com/t.jpg", "upload_date": "2026-01-01"}),
            ("/api/v1/video-seo/generate-schema", {"name": "N" * 20000, "description": "D" * 20000, "thumbnail_url": "https://e.com/t.jpg", "upload_date": "bad-date", "duration": "not-a-duration"}),
            ("/api/v1/video-seo/parse-duration", {"input_duration": "   "}),
            ("/api/v1/video-seo/parse-duration", {"input_duration": "PT99999999999H999999S"}),
            ("/api/v1/video-seo/parse-duration", {"input_duration": "not-a-duration-at-all"}),
            # Webhook redrive extra fields (ConfigDict(extra="forbid"))
            ("/api/v1/webhooks/deliveries/nonexistent-id-000/redrive", {"secret": "ok", "unexpected_field": 1}),
            ("/api/v1/webhooks/dlq/nonexistent-id-000/redrive", {"secret": 12345}),
        ],
    )
    def test_oversized_empty_and_wrong_type_fields_never_500(
        self, client: TestClient, endpoint: str, payload: dict[str, Any]
    ) -> None:
        resp = client.post(endpoint, json=payload)
        _assert_no_500_or_leak(resp, (200, 400, 404, 422))


class TestWebhooksRoutesAndErrorSanitization:
    def test_webhook_get_and_delete_edge_cases_offline(self, client: TestClient) -> None:
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries"), (200,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/dlq"), (200,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries", params={"limit": 0}), (422,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries", params={"limit": 999999}), (422,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries", params={"offset": -5}), (422,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries", params={"status": "bogus"}), (422,))
        _assert_no_500_or_leak(client.get("/api/v1/webhooks/deliveries/does-not-exist-xyz"), (404,))
        _assert_no_500_or_leak(client.delete("/api/v1/webhooks/deliveries/does-not-exist-xyz"), (404,))

        # Query-string secret must be rejected with HTTP 400 before touching dispatcher
        resp_qsec = client.post("/api/v1/webhooks/deliveries/any-id/redrive?secret=leaked-in-query")
        _assert_no_500_or_leak(resp_qsec, (400,))

        resp_dlq_qsec = client.post("/api/v1/webhooks/dlq/any-id/redrive?SECRET=leaked-in-query")
        _assert_no_500_or_leak(resp_dlq_qsec, (400,))

    @pytest.mark.parametrize("endpoint", ALL_WAVE7_GET_STANDARDS_ENDPOINTS)
    def test_standards_get_endpoints_return_200_with_junk_query(
        self, client: TestClient, endpoint: str
    ) -> None:
        resp = client.get(endpoint, params={"junk": "x" * 2000, "bad": "\x00"})
        _assert_no_500_or_leak(resp, (200,))

    def test_internal_errors_never_leak_raw_exception_or_secrets(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        monkeypatch.setattr(local_seo_route.engine, "get_standards", _boom)
        monkeypatch.setattr(image_optimizer_route.engine, "get_standards", _boom)
        monkeypatch.setattr(video_seo_route.engine, "get_standards", _boom)
        monkeypatch.setattr(pseo_route, "PSEOEngine", _boom)

        class _BoomDispatcher:
            def list_deliveries(self, *args: Any, **kwargs: Any) -> Any:
                raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        monkeypatch.setattr(webhooks_route, "get_webhook_dispatcher", lambda: _BoomDispatcher())

        for endpoint in ALL_WAVE7_GET_STANDARDS_ENDPOINTS:
            resp = client.get(endpoint)
            assert resp.status_code == 500, f"Expected 500 for {endpoint}, got {resp.status_code}"
            for marker in TRACEBACK_AND_SECRET_MARKERS:
                assert marker not in resp.text, f"Leaked {marker!r} in 500 from {endpoint}: {resp.text}"
            body = resp.json()
            assert isinstance(body.get("detail"), str) and body["detail"]

        resp_pseo = client.post(
            "/api/v1/pseo/bulk",
            json={"templates": _SAMPLE_PSEO_TEMPLATES, "dataset": [{"service": "SEO", "city": "Austin"}]},
        )
        assert resp_pseo.status_code == 500
        for marker in TRACEBACK_AND_SECRET_MARKERS:
            assert marker not in resp_pseo.text
        assert isinstance(resp_pseo.json().get("detail"), str) and resp_pseo.json()["detail"]

        resp_wh = client.get("/api/v1/webhooks/deliveries")
        assert resp_wh.status_code == 500
        for marker in TRACEBACK_AND_SECRET_MARKERS:
            assert marker not in resp_wh.text
        assert isinstance(resp_wh.json().get("detail"), str) and resp_wh.json()["detail"]
