"""Malformed-input & fuzzing regression suite for Root API Routes Wave 8 (TASK-245).

Fuzzes all 20 mounted endpoints (15 POST + 5 GET) across 5 distinct unfuzzed
performance / edge / mobile route modules via `TestClient(api_app, raise_server_exceptions=False)`:
  1. `src/api/routes/cdn.py`            (`/api/v1/cdn/{audit,audit-batch,generate-rules,standards}`)
  2. `src/api/routes/edge_prerender.py` (`/api/v1/edge-prerender/{detect-bot,evaluate-route,audit-parity,generate-rules,catalog}`)
  3. `src/api/routes/mobile.py`         (`/api/v1/mobile/{audit,audit-parity,generate-fixes,standards}`)
  4. `src/api/routes/server_timing.py`  (`/api/v1/server-timing/{audit-timing,audit-hints,generate-early-hints,catalog}`)
  5. `src/api/routes/inp_loaf.py`       (`/api/v1/inp-loaf/{audit,interaction,standards}`)

Covers:
  - Malformed raw bodies (truncated JSON, empty body, wrong root JSON types, raw null bytes, invalid UTF-8)
  - Non-finite floats (`NaN`, `Infinity`, `-Infinity`) verifying strict HTTP 422 rejection & RFC-8259 JSON responses
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, `javascript:`)
  - Oversized payloads (50KB HTML/headers/UA), empty/whitespace inputs, and wrong nested types
  - GET endpoints with junk query strings
  - Sanitized 500 error-detail guarantees across all 5 route modules (zero raw exception/secret/traceback leakage)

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
    "SECRET_BOOM_WAVE8",
)

ALL_WAVE8_POST_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/cdn/audit",
    "/api/v1/cdn/audit-batch",
    "/api/v1/cdn/generate-rules",
    "/api/v1/edge-prerender/detect-bot",
    "/api/v1/edge-prerender/evaluate-route",
    "/api/v1/edge-prerender/audit-parity",
    "/api/v1/edge-prerender/generate-rules",
    "/api/v1/mobile/audit",
    "/api/v1/mobile/audit-parity",
    "/api/v1/mobile/generate-fixes",
    "/api/v1/server-timing/audit-timing",
    "/api/v1/server-timing/audit-hints",
    "/api/v1/server-timing/generate-early-hints",
    "/api/v1/inp-loaf/audit",
    "/api/v1/inp-loaf/interaction",
)

ALL_WAVE8_GET_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/cdn/standards",
    "/api/v1/edge-prerender/catalog",
    "/api/v1/mobile/standards",
    "/api/v1/server-timing/catalog",
    "/api/v1/inp-loaf/standards",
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


class TestWave8MalformedRawBodies:
    @pytest.mark.parametrize("endpoint", ALL_WAVE8_POST_ENDPOINTS)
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


class TestWave8NonFiniteFloatFuzz:
    @pytest.mark.parametrize(
        "case_name,endpoint,raw_json",
        [
            (
                "server_timing_ttfb_inf",
                "/api/v1/server-timing/audit-timing",
                '{"server_timing_header":"db;dur=50","ttfb_ms":Infinity,"threshold_slow_server_ms":500}',
            ),
            (
                "server_timing_ttfb_nan",
                "/api/v1/server-timing/audit-timing",
                '{"server_timing_header":"db;dur=50","ttfb_ms":NaN}',
            ),
            (
                "server_timing_threshold_inf",
                "/api/v1/server-timing/audit-timing",
                '{"server_timing_header":"db;dur=50","threshold_slow_server_ms":Infinity}',
            ),
            (
                "server_timing_hints_transfer_inf",
                "/api/v1/server-timing/audit-hints",
                '{"hints":[{"url":"https://ex.com/a.css","hint_type":"preload","transfer_size_kb":Infinity}]}',
            ),
            (
                "server_timing_chain_duration_inf",
                "/api/v1/server-timing/audit-hints",
                '{"critical_chain":[{"url":"https://ex.com/a.js","duration_ms":Infinity,"transfer_size_kb":10}]}',
            ),
            (
                "server_timing_chain_size_nan",
                "/api/v1/server-timing/audit-hints",
                '{"critical_chain":[{"url":"https://ex.com/a.js","duration_ms":50,"transfer_size_kb":NaN}]}',
            ),
            (
                "inp_loaf_interaction_input_delay_inf",
                "/api/v1/inp-loaf/interaction",
                '{"interaction":{"interaction_id":"i1","event_type":"click","timestamp_ms":1000,'
                '"subpart_timings":{"input_delay_ms":Infinity,"processing_duration_ms":10,'
                '"presentation_delay_ms":10,"total_duration_ms":Infinity,"dominant_subpart":"input_delay"}}}',
            ),
            (
                "inp_loaf_interaction_timestamp_nan",
                "/api/v1/inp-loaf/interaction",
                '{"interaction":{"interaction_id":"i1","event_type":"click","timestamp_ms":NaN,'
                '"subpart_timings":{"input_delay_ms":10,"processing_duration_ms":10,'
                '"presentation_delay_ms":10,"total_duration_ms":30,"dominant_subpart":"input_delay"}}}',
            ),
            (
                "inp_loaf_interaction_loaf_script_inf",
                "/api/v1/inp-loaf/interaction",
                '{"interaction":{"interaction_id":"i1","event_type":"click",'
                '"subpart_timings":{"input_delay_ms":10,"processing_duration_ms":10,'
                '"presentation_delay_ms":10,"total_duration_ms":30,"dominant_subpart":"input_delay"},'
                '"associated_loaf_entries":[{"frame_duration_ms":100,"blocking_duration_ms":50,'
                '"scripts":[{"source_url":"https://ex.com/a.js","invoker_type":"event-listener","execution_duration_ms":Infinity}]}]}}',
            ),
            (
                "inp_loaf_audit_sample_inf",
                "/api/v1/inp-loaf/audit",
                '{"url":"https://ex.com","interaction_samples":[{"interaction_id":"i1","event_type":"click",'
                '"subpart_timings":{"input_delay_ms":Infinity,"processing_duration_ms":10,'
                '"presentation_delay_ms":10,"total_duration_ms":Infinity,"dominant_subpart":"input_delay"}}]}',
            ),
            (
                "inp_loaf_audit_session_nan",
                "/api/v1/inp-loaf/audit",
                '{"url":"https://ex.com","session_samples":[[{"interaction_id":"i1","event_type":"click",'
                '"subpart_timings":{"input_delay_ms":10,"processing_duration_ms":NaN,'
                '"presentation_delay_ms":10,"total_duration_ms":30,"dominant_subpart":"processing_duration"}}]]}',
            ),
            (
                "cdn_generate_rules_nan_max_age",
                "/api/v1/cdn/generate-rules",
                '{"resource_type":"html","max_age":NaN}',
            ),
            (
                "edge_prerender_ttl_inf",
                "/api/v1/edge-prerender/evaluate-route",
                '{"url":"https://ex.com","user_agent":"Googlebot","cache_ttl_seconds":Infinity}',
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


class TestWave8MalformedUrlsAndDomainEdgeCases:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_cdn_audit_and_batch_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/cdn/audit",
            json={"url": bad_url, "headers": {"Cache-Control": "public, max-age=3600"}},
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/cdn/audit-batch",
            json={"items": [{"url": bad_url, "headers": {"Cache-Control": "no-store"}}]},
        )
        _assert_safe_json_response(r2, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_edge_prerender_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/edge-prerender/evaluate-route",
            json={"url": bad_url, "user_agent": "Googlebot/2.1"},
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/edge-prerender/audit-parity",
            json={
                "url": bad_url,
                "prerendered_html": "<html><title>T</title><body>Hello</body></html>",
                "client_html": "<html><title>T</title><body>Hello</body></html>",
            },
        )
        _assert_safe_json_response(r2, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_mobile_and_inp_loaf_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/mobile/audit",
            json={"url": bad_url, "html": "<html><body><p>Mobile text</p></body></html>"},
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/mobile/audit-parity",
            json={
                "url": bad_url,
                "desktop_html": "<html><body><h1>Desktop</h1></body></html>",
                "mobile_html": "<html><body><h1>Mobile</h1></body></html>",
            },
        )
        _assert_safe_json_response(r2, (200, 400, 422))

        r3 = client.post(
            "/api/v1/inp-loaf/audit",
            json={
                "url": bad_url,
                "interaction_samples": [
                    {
                        "interaction_id": "i1",
                        "event_type": "click",
                        "subpart_timings": {
                            "input_delay_ms": 15.0,
                            "processing_duration_ms": 40.0,
                            "presentation_delay_ms": 10.0,
                            "total_duration_ms": 65.0,
                            "dominant_subpart": "processing_duration",
                        },
                    }
                ],
            },
        )
        _assert_safe_json_response(r3, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_server_timing_hints_and_early_hints_malformed_urls(self, client: TestClient, bad_url: str) -> None:
        r1 = client.post(
            "/api/v1/server-timing/audit-hints",
            json={
                "html_content": f'<link rel="preload" href="{bad_url}" as="style">',
                "link_headers": [f"<{bad_url}>; rel=preload; as=script"],
            },
        )
        _assert_safe_json_response(r1, (200, 400, 422))

        r2 = client.post(
            "/api/v1/server-timing/generate-early-hints",
            json={"preload_styles": [bad_url], "preconnect_origins": [bad_url]},
        )
        _assert_safe_json_response(r2, (200, 400, 422))

    def test_oversized_empty_and_wrong_nested_types(self, client: TestClient) -> None:
        big_str = "A" * 50_000
        cases = [
            ("/api/v1/cdn/audit", {"url": "https://ex.com", "headers": {"Cache-Control": big_str}}, (200, 400, 422)),
            ("/api/v1/cdn/audit-batch", {"items": []}, (200, 400, 422)),
            ("/api/v1/cdn/generate-rules", {"resource_type": "invalid_type", "max_age": -1}, (400, 422)),
            ("/api/v1/edge-prerender/detect-bot", {"user_agent": big_str}, (200, 400, 422)),
            ("/api/v1/edge-prerender/detect-bot", {"user_agent": ""}, (200, 400, 422)),
            ("/api/v1/edge-prerender/audit-parity", {"url": "https://ex.com", "prerendered_html": "", "client_html": ""}, (400, 422)),
            ("/api/v1/edge-prerender/generate-rules", {"platform": "cloudflare", "custom_bot_regex": "[unclosed("}, (200, 400, 422)),
            ("/api/v1/mobile/audit", {"html": f"<html><body>{big_str}</body></html>"}, (200, 400, 422)),
            ("/api/v1/mobile/audit", {"html": ""}, (200, 400, 422)),
            ("/api/v1/mobile/generate-fixes", {}, (200, 400, 422)),
            ("/api/v1/server-timing/audit-timing", {"server_timing_header": "   "}, (400, 422)),
            ("/api/v1/server-timing/audit-timing", {"server_timing_header": f"db;dur=12;desc=\"{big_str}\""}, (200, 400, 422)),
            ("/api/v1/server-timing/audit-hints", {}, (400, 422)),
            ("/api/v1/server-timing/generate-early-hints", {}, (400, 422)),
            ("/api/v1/inp-loaf/audit", {"url": "https://ex.com"}, (400, 422)),
            (
                "/api/v1/inp-loaf/interaction",
                {
                    "interaction": {
                        "interaction_id": "   ",
                        "event_type": "click",
                        "subpart_timings": {
                            "input_delay_ms": 1.0,
                            "processing_duration_ms": 1.0,
                            "presentation_delay_ms": 1.0,
                            "total_duration_ms": 3.0,
                            "dominant_subpart": "input_delay",
                        },
                    }
                },
                (400, 422),
            ),
        ]
        for endpoint, payload, allowed in cases:
            resp = client.post(endpoint, json=payload)
            _assert_safe_json_response(resp, allowed)

    @pytest.mark.parametrize("endpoint", ALL_WAVE8_GET_ENDPOINTS)
    def test_get_endpoints_tolerate_junk_query_params(self, client: TestClient, endpoint: str) -> None:
        resp = client.get(f"{endpoint}?junk=1&x=%00&foo=NaN")
        _assert_safe_json_response(resp, (200,))


class TestWave8Sanitized500Errors:
    def test_internal_exceptions_never_leak_raw_details_across_all_five_modules(
        self,
        client: TestClient,
    ) -> None:
        boom = RuntimeError("SECRET_BOOM_WAVE8: internal db password=hunter2")

        with patch("src.api.routes.cdn.CdnEngine.get_standards", side_effect=boom):
            r = client.get("/api/v1/cdn/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE8" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.edge_prerender.EdgePrerenderEngine.get_catalog", side_effect=boom):
            r = client.get("/api/v1/edge-prerender/catalog")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE8" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.mobile.MobileParityEngine.get_standards", side_effect=boom):
            r = client.get("/api/v1/mobile/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE8" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.server_timing.engine.get_standards", side_effect=boom):
            r = client.get("/api/v1/server-timing/catalog")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE8" not in r.text and "hunter2" not in r.text

        with patch("src.api.routes.inp_loaf.engine.get_catalog", side_effect=boom):
            r = client.get("/api/v1/inp-loaf/standards")
            assert r.status_code == 500
            assert "SECRET_BOOM_WAVE8" not in r.text and "hunter2" not in r.text
