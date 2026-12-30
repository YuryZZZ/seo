"""Malformed-input & fuzzing suite for Wave 6 Root API routes (TASK-242).

Fuzzes all 15 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/cannibalization.py` (4 endpoints)
  - `src/api/routes/competitors.py` (2 endpoints)
  - `src/api/routes/content_gap.py` (2 endpoints)
  - `src/api/routes/ecommerce_seo.py` (3 endpoints)
  - `src/api/routes/information_gain.py` (4 endpoints)

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) in top-level & nested numeric fields + strict RFC-8259 response check
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, DEL, whitespace, javascript:)
  - Oversized payloads, extreme numeric boundaries, bad ISO dates, empty lists, and wrong nested types
  - Sanitized 500 error-detail guarantees (zero raw exception/secret/traceback leaks)

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import json
from typing import Any
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from src.api.cannibalization_engine import KeywordCannibalizationEngine
from src.api.competitor_diff_engine import CompetitorDiffEngine
from src.api.content_gap_engine import ContentGapEngine
from src.api.main import app as api_app
from src.api.routes import ecommerce_seo as ecommerce_route
from src.api.routes import information_gain as info_gain_route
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

ALL_WAVE6_POST_ENDPOINTS = (
    "/api/v1/cannibalization/check",
    "/api/v1/cannibalization/audit-corpus",
    "/api/v1/cannibalization/classify-intent",
    "/api/v1/competitors/diff",
    "/api/v1/content-gap/audit",
    "/api/v1/ecommerce/audit",
    "/api/v1/ecommerce/generate-schema",
    "/api/v1/information-gain/audit",
    "/api/v1/information-gain/freshness-decay",
    "/api/v1/information-gain/compare",
)

ALL_WAVE6_GET_ENDPOINTS = (
    "/api/v1/cannibalization/rules",
    "/api/v1/competitors/rules",
    "/api/v1/content-gap/standards",
    "/api/v1/ecommerce/standards",
    "/api/v1/information-gain/catalog",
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
    if "application/json" in response.headers.get("content-type", "").lower():
        json.loads(body, parse_constant=_reject_nonfinite)


# ==============================================================================
# 1. Malformed raw bodies across all 10 POST endpoints
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE6_POST_ENDPOINTS)
@pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
def test_post_endpoints_reject_malformed_raw_bodies_without_500(
    client: TestClient,
    endpoint: str,
    case_name: str,
    raw_body: bytes,
) -> None:
    resp = client.post(endpoint, content=raw_body, headers={"Content-Type": "application/json"})
    _assert_no_500_or_leak(resp, allowed_statuses=(400, 422))


# ==============================================================================
# 2. Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) across endpoints
# ==============================================================================


NONFINITE_CASES = (
    (
        "/api/v1/cannibalization/check",
        b'{"candidate":{"title":"SEO Guide","focus_keyword":"seo"},"threshold":NaN}',
    ),
    (
        "/api/v1/cannibalization/audit-corpus",
        b'{"pages":[{"title":"SEO Guide","focus_keyword":"seo"}],"threshold":Infinity}',
    ),
    (
        "/api/v1/competitors/diff",
        b'{"target":{"title":"A","focus_keyword":"seo","word_count":NaN},"competitors":[{"url":"https://example.com","title":"B","rank_position":1,"word_count":500}]}',
    ),
    (
        "/api/v1/content-gap/audit",
        b'{"target":{"body_text":"hello"},"competitors":[{"body_text":"world"}],"focus_keyword":"seo","min_consensus_pct":NaN}',
    ),
    (
        "/api/v1/content-gap/audit",
        b'{"target":{"body_text":"hello"},"competitors":[{"body_text":"world"}],"focus_keyword":"seo","min_consensus_pct":Infinity}',
    ),
    (
        "/api/v1/ecommerce/audit",
        b'{"name":"Widget","description":"Great widget","price":NaN}',
    ),
    (
        "/api/v1/ecommerce/audit",
        b'{"name":"Widget","description":"Great widget","price":Infinity}',
    ),
    (
        "/api/v1/ecommerce/audit",
        b'{"name":"Widget","description":"Great widget","price":-Infinity}',
    ),
    (
        "/api/v1/ecommerce/audit",
        b'{"name":"Widget","description":"Great widget","price":19.99,"shipping":{"shipping_rate":Infinity}}',
    ),
    (
        "/api/v1/ecommerce/audit",
        b'{"name":"Widget","description":"Great widget","price":19.99,"variants":[{"name":"Blue","price":Infinity}]}',
    ),
    (
        "/api/v1/ecommerce/generate-schema",
        b'{"product_data":{"name":"Widget","description":"Great widget","price":NaN}}',
    ),
    (
        "/api/v1/ecommerce/generate-schema",
        b'{"product_data":{"name":"Widget","description":"Great widget","price":Infinity}}',
    ),
    (
        "/api/v1/information-gain/audit",
        b'{"content":"Detailed empirical study showing 42% lift.","reference_year":NaN}',
    ),
    (
        "/api/v1/information-gain/freshness-decay",
        b'{"content":"2026 benchmark analysis.","reference_year":Infinity}',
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
def test_malformed_urls_across_all_wave6_routes(client: TestClient, bad_url: str) -> None:
    # cannibalization
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/cannibalization/check",
            json={
                "candidate": {"url": bad_url, "title": "Guide", "focus_keyword": "seo guide"},
                "existing_corpus": [{"url": bad_url, "title": "Old Guide", "focus_keyword": "seo guide"}],
            },
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/cannibalization/audit-corpus",
            json={"pages": [{"url": bad_url, "title": "A", "focus_keyword": "seo"}]},
        )
    )

    # competitors
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/competitors/diff",
            json={
                "target": {"url": bad_url, "title": "Target", "focus_keyword": "seo", "word_count": 500},
                "competitors": [{"url": bad_url, "title": "Comp", "rank_position": 1, "word_count": 1000}],
            },
        )
    )

    # content-gap
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/content-gap/audit",
            json={
                "target": {"url": bad_url, "title": "Target", "body_text": "SEO optimization fundamentals."},
                "competitors": [{"url": bad_url, "title": "Comp", "body_text": "Technical SEO and crawl budget."}],
                "focus_keyword": "technical seo",
            },
        )
    )

    # ecommerce
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/ecommerce/audit",
            json={
                "name": "Pro Widget",
                "description": "High quality widget",
                "price": 49.99,
                "image_urls": [bad_url],
                "variants": [{"name": "Red", "price": 49.99, "image_url": bad_url}],
            },
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/ecommerce/generate-schema",
            json={
                "product_data": {
                    "name": "Pro Widget",
                    "description": "High quality widget",
                    "price": 49.99,
                    "image_urls": [bad_url],
                }
            },
        )
    )


# ==============================================================================
# 4. Oversized strings, bad dates, empty/blank inputs, wrong nested types
# ==============================================================================


def test_oversized_bad_dates_and_wrong_types_never_500(client: TestClient) -> None:
    huge = "word " * 10_000

    # Oversized text & queries
    _assert_no_500_or_leak(client.post("/api/v1/cannibalization/classify-intent", json={"query": huge}))
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/information-gain/audit",
            json={"content": huge, "publication_date": "not-a-valid-date", "target_query": "seo\x00test"},
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/information-gain/freshness-decay",
            json={"content": "   ", "publication_date": "9999-99-99"},
        ),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/information-gain/compare",
            json={"target_content": "Real content with 98% accuracy.", "competitor_contents": ["   "]},
        ),
        allowed_statuses=(400, 422),
    )

    # Empty/invalid nested types & extreme boundaries
    _assert_no_500_or_leak(
        client.post("/api/v1/competitors/diff", json={"target": {"title": "A", "focus_keyword": "k", "word_count": 0}, "competitors": []}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/content-gap/audit",
            json={"target": {"body_text": ""}, "competitors": [], "focus_keyword": ""},
        )
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/ecommerce/audit",
            json={
                "name": "Widget",
                "description": "Desc",
                "price": -999999999.99,
                "gtin": "not-a-gtin-\x00",
                "price_valid_until": "invalid-date",
                "rating_value": 99.0,
            },
        ),
        allowed_statuses=(400, 422),
    )


# ==============================================================================
# 5. All 5 GET rules/standards/catalog routes
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE6_GET_ENDPOINTS)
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
            KeywordCannibalizationEngine,
            "check_candidate",
            "/api/v1/cannibalization/check",
            {"candidate": {"title": "A", "focus_keyword": "seo"}, "existing_corpus": []},
        ),
        (
            CompetitorDiffEngine,
            "diff_competitors",
            "/api/v1/competitors/diff",
            {
                "target": {"title": "A", "focus_keyword": "seo", "word_count": 500},
                "competitors": [{"url": "https://example.com", "title": "B", "rank_position": 1, "word_count": 800}],
            },
        ),
        (
            ContentGapEngine,
            "audit_content_gaps",
            "/api/v1/content-gap/audit",
            {
                "target": {"body_text": "hello"},
                "competitors": [{"body_text": "world"}],
                "focus_keyword": "seo",
            },
        ),
        (
            ecommerce_route._engine,
            "audit_product_seo",
            "/api/v1/ecommerce/audit",
            {"name": "Widget", "description": "Great widget", "price": 19.99},
        ),
        (
            info_gain_route.engine,
            "audit_document",
            "/api/v1/information-gain/audit",
            {"content": "Empirical study with 42% lift in throughput."},
        ),
    ]

    for target_obj, attr_name, endpoint, payload in cases:
        with mock.patch.object(target_obj, attr_name, side_effect=secret_exc):
            resp = client.post(endpoint, json=payload)
        expected_codes = (400, 500) if endpoint.startswith("/api/v1/ecommerce/") else (500,)
        assert resp.status_code in expected_codes, f"Expected {expected_codes} on {endpoint}, got {resp.status_code}: {resp.text[:300]}"
        body = resp.text
        for marker in TRACEBACK_AND_SECRET_MARKERS:
            assert marker not in body, f"Leaked {marker!r} in error response on {endpoint}: {body}"
        data = json.loads(body, parse_constant=_reject_nonfinite)
        assert isinstance(data.get("detail"), str) and data["detail"]
