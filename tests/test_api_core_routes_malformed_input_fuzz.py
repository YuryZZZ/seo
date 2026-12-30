"""Malformed-input fuzzing suite for Root Core API routes (TASK-199).

Fuzzes all 5 core route modules via TestClient:
  - src/api/routes/audit.py
  - src/api/routes/validation.py
  - src/api/routes/geo_optimizer.py
  - src/api/routes/decay.py
  - src/api/routes/local_preload.py

Covers malformed JSON, invalid UTF-8 bytes, null bytes, NaN/Infinity/-Infinity
floats, malformed IPv6 URLs, wrong JSON types, empty/whitespace payloads,
invalid path parameters, and oversized fields. Asserts every fuzzed request
returns a clean 4xx (or safe handled 200 where fallback is intentional) and
NEVER an HTTP 5xx crash, unhandled exception, or raw traceback leak.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.main import app as cli_serve_app
from src.middleware_security import RateLimitingMiddleware

TRACEBACK_MARKERS = ("Traceback (most recent call last)", "File \"", "ValueError:", "KeyError:")

ALL_CORE_POST_ENDPOINTS = (
    "/api/v1/audit/content",
    "/api/v1/validation/audit",
    "/api/v1/validation/gate/helpful_content",
    "/api/v1/geo-optimizer/audit",
    "/api/v1/geo-optimizer/synthesize-bluf",
    "/api/v1/geo-optimizer/chunk-audit",
    "/api/v1/decay/audit",
    "/api/v1/decay/refresh-strategy",
    "/api/v1/decay/diff",
    "/api/v1/decay/refresh",
    "/api/v1/local/preload/costs-contracts/blueprint",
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
    ("invalid_utf8", b'\xff\xfe{"content": "bad"}'),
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
    _reset_rate_limiter(cli_serve_app)
    yield
    _reset_rate_limiter(api_app)
    _reset_rate_limiter(cli_serve_app)


@pytest.fixture(scope="module")
def client() -> Any:
    with TestClient(api_app, raise_server_exceptions=False) as test_client:
        yield test_client


def _assert_safe_response(response: Any, allowed_statuses: tuple[int, ...]) -> None:
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected one of {allowed_statuses}): "
        f"{response.text[:300]}"
    )
    assert response.status_code < 500, f"Unexpected 5xx response: {response.text[:300]}"
    for marker in TRACEBACK_MARKERS:
        assert marker not in response.text
    # Ensure response body is valid RFC-8259 JSON
    response.json()


class TestMalformedJsonAndWrongTypes:
    @pytest.mark.parametrize("endpoint", ALL_CORE_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_malformed_or_wrong_type_body_never_500s(
        self, client: TestClient, endpoint: str, case_name: str, raw_body: bytes
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        # Note: ContentValidationRequest has defaults for some fields, so `{}` may return 422
        _assert_safe_response(resp, (400, 422))


class TestNonFiniteFloatJsonFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            ("/api/v1/audit/content", '{"content": "Valid text", "topic": NaN}'),
            ("/api/v1/validation/audit", '{"content": NaN}'),
            ("/api/v1/validation/gate/helpful_content", '{"content": Infinity}'),
            ("/api/v1/geo-optimizer/audit", '{"content": NaN}'),
            (
                "/api/v1/geo-optimizer/synthesize-bluf",
                '{"query": "q", "key_facts": ["f"], "word_limit": NaN}',
            ),
            (
                "/api/v1/geo-optimizer/chunk-audit",
                '{"content": "sample text", "chunk_size_words": -Infinity}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://ex.com", "title": "t", "content": "c", '
                '"focus_keyword": "k", "last_modified_iso": "2024-01-01", '
                '"current_30_clicks": 10, "baseline_90_clicks": 100}], '
                '"traffic_weight": NaN, "time_weight": Infinity}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://ex.com", "title": "t", "content": "c", '
                '"focus_keyword": "k", "last_modified_iso": "2024-01-01", '
                '"current_30_clicks": 10, "baseline_90_clicks": 100, '
                '"current_position": NaN, "baseline_position": -Infinity}]}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://ex.com", "title": "t", "content": "c", '
                '"focus_keyword": "k", "last_modified_iso": "2024-01-01", '
                '"current_30_clicks": 10, "baseline_90_clicks": 100, '
                '"current_position": Infinity, "baseline_position": Infinity}]}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://ex.com", "title": "t", "content": "c", '
                '"focus_keyword": "k", "last_modified_iso": "2024-01-01", '
                '"current_30_clicks": 10, "baseline_90_clicks": 100}], '
                '"custom_half_life_days": Infinity}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://ex.com", "title": "t", "content": "c", '
                '"focus_keyword": "k", "last_modified_iso": "2024-01-01", '
                '"current_30_clicks": 10, "baseline_90_clicks": 100}], '
                '"minimum_decay_threshold": NaN}',
            ),
            (
                "/api/v1/decay/refresh-strategy",
                '{"url": "https://ex.com", "current_content": "old 2022 text", '
                '"focus_keyword": "seo", "decay_score": NaN}',
            ),
            (
                "/api/v1/decay/refresh-strategy",
                '{"url": "https://ex.com", "current_content": "old 2022 text", '
                '"focus_keyword": "seo", "decay_score": Infinity}',
            ),
            (
                "/api/v1/decay/diff",
                '{"original_content": "a", "updated_content": "b", "context_lines": NaN}',
            ),
            (
                "/api/v1/decay/refresh",
                '{"url": "https://ex.com", "target_year": Infinity}',
            ),
            (
                "/api/v1/local/preload/costs-contracts/blueprint",
                '{"clause_family": NaN, "page_type": Infinity}',
            ),
        ],
    )
    def test_nan_and_infinity_floats_return_clean_422(
        self, client: TestClient, endpoint: str, raw_json: str
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_json.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        _assert_safe_response(resp, (422,))
        assert "detail" in resp.json()

    def test_cli_serve_app_also_returns_clean_422_for_nan_float(self) -> None:
        with TestClient(cli_serve_app, raise_server_exceptions=False) as serve_client:
            resp = serve_client.post(
                "/api/v1/audit/content",
                content=b'{"content": "Valid text", "topic": NaN}',
                headers={"Content-Type": "application/json"},
            )
        _assert_safe_response(resp, (422,))


class TestDomainSpecificMalformedInputs:
    def test_audit_routes_malformed_ipv6_null_bytes_and_bad_uuid(self, client: TestClient) -> None:
        for payload, allowed in [
            (
                {
                    "content": "Hello world content for audit.",
                    "canonical_url": "http://[::1",
                    "focus_keyword": "hello",
                    "topic": "seo",
                },
                (200, 400, 422),
            ),
            (
                {
                    "content": "Hello\x00world",
                    "canonical_url": "https://ex.com/\x00",
                    "focus_keyword": "\x00",
                    "seo_title": "\x00",
                    "meta_description": "\x00",
                    "schema_markup": {"@context": 123, "@type": ["Article", None]},
                },
                (200, 400, 422),
            ),
            ({"content": "", "focus_keyword": "seo"}, (400, 422)),
            ({"content": "word " * 5000, "focus_keyword": "word"}, (200, 400, 422)),
        ]:
            resp = client.post("/api/v1/audit/content", json=payload)
            _assert_safe_response(resp, allowed)

        for path, allowed in [
            ("/api/v1/jobs/not-a-uuid/audit", (422,)),
            ("/api/v1/jobs/%00/audit", (422,)),
            ("/api/v1/jobs/00000000-0000-0000-0000-000000000000/audit", (404,)),
            ("/api/v1/audit/rules", (200,)),
        ]:
            resp = client.get(path)
            _assert_safe_response(resp, allowed)

    def test_validation_routes_malformed_ipv6_null_bytes_and_gates(self, client: TestClient) -> None:
        for payload in (
            {
                "content": "<h1>Hi</h1><p>Valid text</p>",
                "target_url": "http://[::1",
                "canonical_url": "http://[::1:99999",
            },
            {
                "content": "\x00\x00\x00",
                "target_url": "https://ex.com/\x00",
                "focus_keyword": "\x00",
                "title": "\x00",
                "meta_description": "\x00",
            },
            {"content": ""},
        ):
            resp = client.post("/api/v1/validation/audit", json=payload)
            _assert_safe_response(resp, (200, 400, 422))

        r_bad_gate = client.post(
            "/api/v1/validation/gate/bad%00gate", json={"content": "Hello world"}
        )
        _assert_safe_response(r_bad_gate, (404, 422))

        r_ipv6_gate = client.post(
            "/api/v1/validation/gate/helpful_content",
            json={
                "content": "<h1>Hi</h1><p>Body</p>",
                "target_url": "http://[::1",
                "canonical_url": "http://[::1",
            },
        )
        _assert_safe_response(r_ipv6_gate, (200, 400, 422))
        _assert_safe_response(client.get("/api/v1/validation/standards"), (200,))

    def test_geo_optimizer_routes_malformed_ipv6_null_bytes_and_empty(self, client: TestClient) -> None:
        _assert_safe_response(
            client.post(
                "/api/v1/geo-optimizer/audit",
                json={"content": "Hello\x00 world 50% fact.", "target_query": "q\x00", "url": "http://[::1"},
            ),
            (200, 400, 422),
        )
        _assert_safe_response(
            client.post("/api/v1/geo-optimizer/audit", json={"content": "   "}),
            (400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/geo-optimizer/synthesize-bluf",
                json={"query": "what is seo\x00", "key_facts": ["fact\x00"], "word_limit": 50},
            ),
            (200, 400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/geo-optimizer/synthesize-bluf",
                json={"query": "   ", "key_facts": []},
            ),
            (400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/geo-optimizer/chunk-audit",
                json={"content": "\x00\x00 hello", "chunk_size_words": 50},
            ),
            (200, 400, 422),
        )
        for bad_chunk_size in (0, -5):
            _assert_safe_response(
                client.post(
                    "/api/v1/geo-optimizer/chunk-audit",
                    json={"content": "hello world", "chunk_size_words": bad_chunk_size},
                ),
                (400, 422),
            )
        _assert_safe_response(client.get("/api/v1/geo-optimizer/benchmarks"), (200,))

    def test_decay_routes_malformed_dates_ipv6_null_bytes_and_empty(self, client: TestClient) -> None:
        _assert_safe_response(
            client.post("/api/v1/decay/audit", json={"pages": []}),
            (422,),
        )
        for bad_page in (
            {
                "url": "http://[::1",
                "title": "t\x00",
                "content": "c\x00",
                "focus_keyword": "k\x00",
                "last_modified_iso": "not-a-date\x00",
                "current_30_clicks": 0,
                "baseline_90_clicks": 0,
            },
            {
                "url": "https://example.com/future",
                "title": "Future",
                "content": "Future content",
                "focus_keyword": "future",
                "last_modified_iso": "2099-01-01T00:00:00Z",
                "current_30_clicks": 10,
                "baseline_90_clicks": 0,
            },
        ):
            _assert_safe_response(
                client.post("/api/v1/decay/audit", json={"pages": [bad_page]}),
                (200, 400, 422),
            )

        for bad_hl in (0, -10):
            _assert_safe_response(
                client.post(
                    "/api/v1/decay/audit",
                    json={
                        "pages": [
                            {
                                "url": "https://example.com/p",
                                "title": "t",
                                "content": "c",
                                "focus_keyword": "k",
                                "last_modified_iso": "2024-01-01",
                                "current_30_clicks": 10,
                                "baseline_90_clicks": 100,
                            }
                        ],
                        "custom_half_life_days": bad_hl,
                    },
                ),
                (400, 422),
            )

        _assert_safe_response(
            client.post(
                "/api/v1/decay/refresh-strategy",
                json={"url": "https://example.com", "current_content": "   ", "focus_keyword": "seo"},
            ),
            (422,),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/decay/refresh-strategy",
                json={"url": "http://[::1", "current_content": "old 2022 text\x00", "focus_keyword": "seo\x00"},
            ),
            (200, 400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/decay/diff",
                json={"original_content": "a\x00b", "updated_content": "c\x00d", "context_lines": -5},
            ),
            (400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/decay/diff",
                json={"original_content": "a\x00b", "updated_content": "c\x00d"},
            ),
            (200, 400, 422),
        )
        _assert_safe_response(
            client.post(
                "/api/v1/decay/refresh",
                json={"url": "http://[::1", "missing_lsi": ["\x00"], "target_year": 2026},
            ),
            (404,),
        )
        _assert_safe_response(client.get("/api/v1/decay/standards"), (200,))
        _assert_safe_response(client.get("/api/v1/decay/queue"), (200,))

    def test_local_preload_routes_malformed_ipv6_null_bytes_and_oversized(
        self, client: TestClient
    ) -> None:
        _assert_safe_response(client.get("/api/v1/local/preload/costs-contracts"), (200,))

        for payload in (
            {"clause_family": "", "page_type": ""},
            {"clause_family": "termination\x00", "page_type": "overview\x00"},
            {"clause_family": "unknown", "page_type": "unknown"},
        ):
            _assert_safe_response(
                client.post("/api/v1/local/preload/costs-contracts/blueprint", json=payload),
                (422,),
            )

        for payload in (
            {
                "clause_family": "termination",
                "page_type": "overview",
                "own_domain": "http://[::1",
                "location": "UK\x00",
            },
            {
                "clause_family": "termination",
                "page_type": "overview",
                "own_domain": "http://[::1:99999",
                "location": "A" * 10000,
            },
        ):
            resp = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=payload)
            _assert_safe_response(resp, (200, 400, 422))
            if resp.status_code == 200:
                # Malformed IPv6 own_domain must fall back safely to default domain
                assert "[::1" not in resp.json()["own_domain"]
