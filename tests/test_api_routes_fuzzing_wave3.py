"""Malformed-input & fuzzing suite for Wave 3 Root API routes (TASK-235).

Fuzzes all 17 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/canonical.py` (3 endpoints)
  - `src/api/routes/hreflang.py` (3 endpoints)
  - `src/api/routes/indexnow.py` (3 endpoints)
  - `src/api/routes/redirects.py` (4 endpoints)
  - `src/api/routes/sitemap.py` (4 endpoints)

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) in numeric & nested fields + strict RFC-8259 response check
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, DEL, whitespace, javascript:)
  - Oversized payloads, extreme numeric boundaries, malformed/entity-bomb XML, empty lists, and wrong nested types
  - Sanitized 500 error-detail guarantees (zero raw exception/secret/traceback leaks)

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import json
from typing import Any
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from src.api.canonical_engine import CanonicalEngine
from src.api.hreflang_engine import HreflangEngine
from src.api.indexnow_engine import IndexNowEngine
from src.api.main import app as api_app
from src.api.redirect_engine import RedirectEngine
from src.api.routes import sitemap as sitemap_route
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

ALL_WAVE3_POST_ENDPOINTS = (
    "/api/v1/canonical/canonicalize",
    "/api/v1/canonical/audit-cluster",
    "/api/v1/hreflang/audit",
    "/api/v1/hreflang/generate",
    "/api/v1/indexnow/submit",
    "/api/v1/indexnow/generate-key",
    "/api/v1/redirects/trace",
    "/api/v1/redirects/audit-batch",
    "/api/v1/redirects/generate-rules",
    "/api/v1/sitemap/parse",
    "/api/v1/sitemap/audit-parity",
    "/api/v1/sitemap/generate",
)

ALL_WAVE3_GET_ENDPOINTS = (
    "/api/v1/canonical/policies",
    "/api/v1/hreflang/catalog",
    "/api/v1/indexnow/endpoints",
    "/api/v1/redirects/standards",
    "/api/v1/sitemap/standards",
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
    "https://example.com/ok\x7f",
    "javascript:alert(1)",
    "   ",
)


def _reject_nonfinite(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant in response: {token!r}")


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
        f"Unexpected HTTP {response.status_code} on {response.request.method} {response.request.url}: "
        f"{response.text[:400]}"
    )
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected one of {allowed_statuses}): {response.text[:400]}"
    )
    body = response.text
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in body, f"Leaked {marker!r} in response: {body[:400]}"
    # Every JSON response must be strictly RFC-8259 compliant (no NaN/Infinity emitted)
    if "application/json" in response.headers.get("content-type", "").lower():
        json.loads(body, parse_constant=_reject_nonfinite)


# ==============================================================================
# 1. Malformed raw bodies across all 12 POST endpoints
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE3_POST_ENDPOINTS)
@pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
def test_post_endpoints_reject_malformed_raw_bodies_without_500(
    client: TestClient,
    endpoint: str,
    case_name: str,
    raw_body: bytes,
) -> None:
    resp = client.post(endpoint, content=raw_body, headers={"Content-Type": "application/json"})
    allowed = (200, 400, 422) if (case_name == "empty_object" and endpoint == "/api/v1/redirects/audit-batch") else (400, 422)
    _assert_no_500_or_leak(resp, allowed_statuses=allowed)


# ==============================================================================
# 2. Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) across endpoints
# ==============================================================================


NONFINITE_CASES = (
    ("/api/v1/canonical/canonicalize", b'{"url":"https://example.com/p","max_indexable_facets":NaN}'),
    ("/api/v1/canonical/canonicalize", b'{"url":"https://example.com/p","max_indexable_facets":Infinity}'),
    ("/api/v1/canonical/audit-cluster", b'{"urls":["https://example.com/p"],"max_indexable_facets":-Infinity}'),
    ("/api/v1/indexnow/generate-key", b'{"host":"example.com","key_length":NaN}'),
    ("/api/v1/indexnow/generate-key", b'{"host":"example.com","key_length":Infinity}'),
    (
        "/api/v1/redirects/trace",
        b'{"initial_url":"https://example.com/a","hops":[{"from_url":"https://example.com/a","to_url":"https://example.com/b","status_code":301,"latency_ms":NaN}]}',
    ),
    (
        "/api/v1/redirects/trace",
        b'{"initial_url":"https://example.com/a","hops":[{"from_url":"https://example.com/a","to_url":"https://example.com/b","status_code":301,"latency_ms":Infinity}]}',
    ),
    (
        "/api/v1/redirects/trace",
        b'{"initial_url":"https://example.com/a","hops":[{"from_url":"https://example.com/a","to_url":"https://example.com/b","status_code":301,"latency_ms":-Infinity}]}',
    ),
    (
        "/api/v1/redirects/generate-rules",
        b'{"format":"nginx","status_code":NaN,"redirect_pairs":[{"source":"/a","target":"/b"}]}',
    ),
    (
        "/api/v1/sitemap/generate",
        b'{"is_index":false,"urls":[{"loc":"https://example.com/a","priority":NaN}]}',
    ),
    (
        "/api/v1/sitemap/generate",
        b'{"is_index":false,"urls":[{"loc":"https://example.com/a","priority":Infinity}]}',
    ),
    (
        "/api/v1/sitemap/audit-parity",
        b'{"sitemap_urls":["https://example.com/a"],"crawled_pages":[{"url":"https://example.com/a","status_code":NaN}]}',
    ),
    (
        "/api/v1/hreflang/audit",
        b'{"cluster":[{"url":"https://example.com/a","tags":[{"lang_code":"en","url":"https://example.com/a"}]}],"check_x_default":NaN}',
    ),
)


@pytest.mark.parametrize("endpoint,raw_body", NONFINITE_CASES)
def test_nonfinite_json_floats_never_500_or_emit_nan(
    client: TestClient,
    endpoint: str,
    raw_body: bytes,
) -> None:
    resp = client.post(endpoint, content=raw_body, headers={"Content-Type": "application/json"})
    _assert_no_500_or_leak(resp, allowed_statuses=(400, 422))


# ==============================================================================
# 3. Malformed URLs across all 5 route families
# ==============================================================================


@pytest.mark.parametrize("bad_url", MALFORMED_URLS)
def test_malformed_urls_across_all_wave3_routes(client: TestClient, bad_url: str) -> None:
    # canonical
    _assert_no_500_or_leak(client.post("/api/v1/canonical/canonicalize", json={"url": bad_url}))
    _assert_no_500_or_leak(client.post("/api/v1/canonical/audit-cluster", json={"urls": [bad_url]}))

    # hreflang
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/hreflang/audit",
            json={
                "cluster": [
                    {
                        "url": bad_url,
                        "canonical_url": bad_url,
                        "tags": [{"lang_code": "en-US", "url": bad_url}],
                    }
                ],
                "check_x_default": True,
            },
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/hreflang/generate",
            json={"url_map": {"en-US": bad_url}, "default_url": bad_url},
        ),
        allowed_statuses=(400, 422),
    )

    # indexnow
    _assert_no_500_or_leak(
        client.post("/api/v1/indexnow/generate-key", json={"host": bad_url}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/indexnow/submit",
            json={
                "host": "example.com",
                "key": "abcdef1234567890",
                "url_list": [bad_url],
                "dry_run": True,
            },
        ),
        allowed_statuses=(400, 422),
    )

    # redirects
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/redirects/trace",
            json={
                "initial_url": bad_url,
                "final_canonical_url": bad_url,
                "hops": [{"from_url": bad_url, "to_url": "https://example.com/ok", "status_code": 301}],
            },
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/redirects/audit-batch",
            json={"traces": [{"initial_url": bad_url, "hops": []}]},
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/redirects/generate-rules",
            json={
                "format": "nginx",
                "status_code": 301,
                "redirect_pairs": [{"source": bad_url, "target": "https://example.com/new"}],
            },
        )
    )

    # sitemap
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/sitemap/generate",
            json={"is_index": False, "urls": [{"loc": bad_url}]},
        ),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/sitemap/audit-parity",
            json={
                "sitemap_urls": [bad_url],
                "crawled_pages": [{"url": bad_url, "status_code": 200, "canonical_url": bad_url}],
            },
        )
    )


# ==============================================================================
# 4. Oversized strings, wrong nested types, extreme boundaries, corrupt/XXE XML
# ==============================================================================


def test_oversized_wrong_types_and_xml_fuzzing_never_500(client: TestClient) -> None:
    huge = "a" * 50_000

    # Oversized URL / host / brief strings
    _assert_no_500_or_leak(
        client.post("/api/v1/canonical/canonicalize", json={"url": f"https://example.com/{huge}?utm_source={huge}"})
    )
    _assert_no_500_or_leak(
        client.post("/api/v1/indexnow/generate-key", json={"host": f"{huge}.com", "key_length": 999999}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post("/api/v1/redirects/trace", json={"initial_url": f"https://example.com/{huge}", "hops": []})
    )

    # Wrong nested types
    _assert_no_500_or_leak(
        client.post("/api/v1/canonical/audit-cluster", json={"urls": [123, None, {"k": "v"}]}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post("/api/v1/hreflang/audit", json={"cluster": "not-a-list"}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post("/api/v1/redirects/generate-rules", json={"format": "invalid_fmt", "redirect_pairs": []}),
        allowed_statuses=(400, 422),
    )

    # Corrupt, non-sitemap, huge, and DOCTYPE/entity XML payloads on /api/v1/sitemap/parse
    for xml_payload in (
        "<urlset><url><loc>unclosed",
        "<not-a-sitemap><item>1</item></not-a-sitemap>",
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom">]><urlset><url><loc>https://example.com/&xxe;</loc></url></urlset>',
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/{huge}</loc></url></urlset>',
    ):
        _assert_no_500_or_leak(client.post("/api/v1/sitemap/parse", json={"xml_content": xml_payload}))


# ==============================================================================
# 5. All 5 GET catalog/standards/policies/endpoints routes
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE3_GET_ENDPOINTS)
def test_get_endpoints_return_200_valid_json_with_fuzz_query(client: TestClient, endpoint: str) -> None:
    resp = client.get(f"{endpoint}?fuzz=%00&limit=NaN")
    _assert_no_500_or_leak(resp, allowed_statuses=(200,))
    assert resp.headers.get("x-content-type-options") == "nosniff"


# ==============================================================================
# 6. Sanitized 500 error-detail guarantees (zero raw secret / traceback leaks)
# ==============================================================================


def test_sanitized_500_error_details_across_all_5_route_modules(client: TestClient) -> None:
    secret_exc = RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal failure")

    cases = [
        (
            CanonicalEngine,
            "canonicalize_url",
            "/api/v1/canonical/canonicalize",
            {"url": "https://example.com/a"},
        ),
        (
            HreflangEngine,
            "audit_cluster",
            "/api/v1/hreflang/audit",
            {"cluster": [{"url": "https://example.com/a", "tags": [{"lang_code": "en", "url": "https://example.com/a"}]}]},
        ),
        (
            IndexNowEngine,
            "submit",
            "/api/v1/indexnow/submit",
            {"host": "example.com", "key": "abcdef1234567890", "url_list": ["https://example.com/a"], "dry_run": True},
        ),
        (
            RedirectEngine,
            "trace_path",
            "/api/v1/redirects/trace",
            {"initial_url": "https://example.com/a", "hops": []},
        ),
        (
            sitemap_route.engine,
            "parse_sitemap",
            "/api/v1/sitemap/parse",
            {"xml_content": "<urlset></urlset>"},
        ),
    ]

    for target_obj, attr_name, endpoint, payload in cases:
        with mock.patch.object(target_obj, attr_name, side_effect=secret_exc):
            resp = client.post(endpoint, json=payload)
        assert resp.status_code == 500, f"Expected 500 on {endpoint}, got {resp.status_code}"
        body = resp.text
        for marker in TRACEBACK_AND_SECRET_MARKERS:
            assert marker not in body, f"Leaked {marker!r} in 500 response on {endpoint}: {body}"
        data = json.loads(body, parse_constant=_reject_nonfinite)
        assert isinstance(data.get("detail"), str) and data["detail"]
