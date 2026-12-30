"""Malformed-input & fuzzing suite for Wave 4 Root API routes (TASK-236).

Fuzzes all 17 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/cwv.py`
  - `src/api/routes/decay.py`
  - `src/api/routes/entity_embedding.py` (canonical entity route module; no `entities.py` exists)
  - `src/api/routes/eeat.py`
  - `src/api/routes/geo.py`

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

from src.api.cwv_engine import CWVEngine
from src.api.eeat_engine import EEATEngine
from src.api.geo_simulator_engine import GeoSimulatorEngine
from src.api.main import app as api_app
from src.api.routes import entity_embedding as entity_embedding_route
from src.decay import EnterpriseContentDecayEngine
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

ALL_WAVE4_POST_ENDPOINTS = (
    "/api/v1/cwv/diagnose",
    "/api/v1/decay/audit",
    "/api/v1/decay/refresh-strategy",
    "/api/v1/decay/diff",
    "/api/v1/decay/refresh",
    "/api/v1/entity-embedding/extract-and-disambiguate",
    "/api/v1/entity-embedding/cross-lingual-parity",
    "/api/v1/entity-embedding/similarity",
    "/api/v1/eeat/evaluate",
    "/api/v1/eeat/author-audit",
    "/api/v1/geo/simulate",
)

ALL_WAVE4_GET_ENDPOINTS = (
    "/api/v1/cwv/thresholds",
    "/api/v1/decay/standards",
    "/api/v1/decay/queue",
    "/api/v1/entity-embedding/catalog",
    "/api/v1/eeat/benchmarks",
    "/api/v1/geo/guidelines",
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
    @pytest.mark.parametrize("endpoint", ALL_WAVE4_POST_ENDPOINTS)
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
        # CWVDiagnosticRequest has all-optional fields, so `{}` validly yields 200
        allowed = (200, 400, 422) if (endpoint == "/api/v1/cwv/diagnose" and case_name == "empty_object") else (400, 422)
        _assert_no_500_or_leak(resp, allowed)


class TestNonFiniteFloatJsonFuzz:
    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            ("/api/v1/cwv/diagnose", '{"url": "https://example.com/", "lcp_ms": NaN}'),
            ("/api/v1/cwv/diagnose", '{"url": "https://example.com/", "inp_ms": Infinity}'),
            ("/api/v1/cwv/diagnose", '{"url": "https://example.com/", "cls": -Infinity}'),
            ("/api/v1/cwv/diagnose", '{"url": "https://example.com/", "fcp_ms": NaN, "ttfb_ms": Infinity}'),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://example.com/a", "last_modified": "2024-01-01T00:00:00Z", "current_30_clicks": 10, "baseline_90_clicks": 300, "current_position": NaN}], "custom_half_life_days": 180}',
            ),
            (
                "/api/v1/decay/audit",
                '{"pages": [{"url": "https://example.com/a", "last_modified": "2024-01-01T00:00:00Z", "current_30_clicks": 10, "baseline_90_clicks": 300}], "traffic_weight": Infinity, "time_weight": -Infinity}',
            ),
            (
                "/api/v1/decay/refresh-strategy",
                '{"url": "https://example.com/a", "current_content": "Old text", "focus_keyword": "seo", "decay_score": NaN}',
            ),
            (
                "/api/v1/decay/diff",
                '{"original_content": "Old", "updated_content": "New", "context_lines": Infinity}',
            ),
            (
                "/api/v1/decay/refresh",
                '{"url": "https://example.com/blog/seo-trends-2024", "target_year": NaN}',
            ),
            (
                "/api/v1/entity-embedding/extract-and-disambiguate",
                '{"text": NaN}',
            ),
            (
                "/api/v1/entity-embedding/cross-lingual-parity",
                '{"source_text": "Hello", "target_text": Infinity}',
            ),
            (
                "/api/v1/entity-embedding/similarity",
                '{"text_a": "Hello", "text_b": -Infinity}',
            ),
            (
                "/api/v1/eeat/evaluate",
                '{"content_text": NaN}',
            ),
            (
                "/api/v1/eeat/author-audit",
                '{"author_name": "Dr. Jane", "publications_count": Infinity}',
            ),
            (
                "/api/v1/geo/simulate",
                '{"query": "seo", "content": NaN}',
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
    def test_cwv_diagnose_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/cwv/diagnose",
            json={
                "url": bad_url,
                "lcp_ms": 2100.0,
                "inp_ms": 150.0,
                "cls": 0.05,
                "html_content": f'<html><head><link rel="preload" href="{bad_url}"></head><body><img src="{bad_url}"></body></html>',
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_decay_endpoints_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_audit = client.post(
            "/api/v1/decay/audit",
            json={
                "pages": [
                    {
                        "url": bad_url,
                        "last_modified": "2024-01-01T00:00:00Z",
                        "current_30_clicks": 20,
                        "baseline_90_clicks": 600,
                    }
                ]
            },
        )
        _assert_no_500_or_leak(resp_audit, (200, 400, 422))

        resp_strat = client.post(
            "/api/v1/decay/refresh-strategy",
            json={
                "url": bad_url,
                "current_content": "Legacy guide from 2023 about SEO.",
                "focus_keyword": "seo guide",
            },
        )
        _assert_no_500_or_leak(resp_strat, (200, 400, 422))

        resp_ref = client.post("/api/v1/decay/refresh", json={"url": bad_url})
        _assert_no_500_or_leak(resp_ref, (200, 400, 404, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_eeat_endpoints_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp_eval = client.post(
            "/api/v1/eeat/evaluate",
            json={
                "url": bad_url,
                "content_text": "Peer-reviewed clinical SEO analysis with cited data.",
                "author_name": "Dr. Alex Smith",
                "author_same_as": [bad_url],
                "outbound_links": [bad_url],
            },
        )
        _assert_no_500_or_leak(resp_eval, (200, 400, 422))

        resp_author = client.post(
            "/api/v1/eeat/author-audit",
            json={
                "author_name": "Dr. Alex Smith",
                "same_as_links": [bad_url],
                "publications_count": 5,
            },
        )
        _assert_no_500_or_leak(resp_author, (200, 400, 422))

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_geo_simulate_malformed_url_never_500s(self, client: TestClient, bad_url: str) -> None:
        resp = client.post(
            "/api/v1/geo/simulate",
            json={
                "query": "what is technical seo",
                "content": "Technical SEO ensures search engines can crawl and index pages efficiently.",
                "url": bad_url,
            },
        )
        _assert_no_500_or_leak(resp, (200, 400, 422))


class TestOversizedWrongTypesAndBoundaryFuzz:
    @pytest.mark.parametrize(
        "endpoint,payload",
        [
            # CWV boundary cases
            ("/api/v1/cwv/diagnose", {"lcp_ms": -100.0, "inp_ms": -5.0, "cls": -1.0, "fcp_ms": -1.0, "ttfb_ms": -1.0}),
            ("/api/v1/cwv/diagnose", {"lcp_ms": 0.0, "inp_ms": 0.0, "cls": 0.0, "fcp_ms": 0.0, "ttfb_ms": 0.0}),
            ("/api/v1/cwv/diagnose", {"lcp_ms": 1e12, "cls": 1e6, "html_content": "<div>" * 10000}),
            # Decay boundary cases
            ("/api/v1/decay/audit", {"pages": []}),
            ("/api/v1/decay/audit", {"pages": "not-a-list"}),
            (
                "/api/v1/decay/audit",
                {
                    "pages": [
                        {
                            "url": "https://example.com/a",
                            "last_modified": "not-a-date",
                            "current_30_clicks": 0,
                            "baseline_90_clicks": 0,
                        }
                    ]
                },
            ),
            ("/api/v1/decay/refresh-strategy", {"url": "https://example.com/a", "current_content": "   ", "focus_keyword": "seo"}),
            ("/api/v1/decay/refresh-strategy", {"url": "https://example.com/a", "current_content": "word " * 15000, "focus_keyword": "seo"}),
            ("/api/v1/decay/diff", {"original_content": "", "updated_content": "", "context_lines": -5}),
            ("/api/v1/decay/diff", {"original_content": "a\n" * 5000, "updated_content": "b\n" * 5000}),
            ("/api/v1/decay/refresh", {"url": "https://unknown.example.com/not-in-store"}),
            # Entity embedding boundary cases
            ("/api/v1/entity-embedding/extract-and-disambiguate", {"text": ""}),
            ("/api/v1/entity-embedding/extract-and-disambiguate", {"text": "   "}),
            ("/api/v1/entity-embedding/extract-and-disambiguate", {"text": "Google Search Engine " * 3000}),
            ("/api/v1/entity-embedding/cross-lingual-parity", {"source_text": "", "target_text": "Hola"}),
            ("/api/v1/entity-embedding/cross-lingual-parity", {"source_text": "Hello", "target_text": "   "}),
            ("/api/v1/entity-embedding/cross-lingual-parity", {"source_text": "Apple " * 2000, "target_text": "Manzana " * 2000}),
            ("/api/v1/entity-embedding/similarity", {"text_a": "", "text_b": "World"}),
            ("/api/v1/entity-embedding/similarity", {"text_a": "Hello", "text_b": "   "}),
            ("/api/v1/entity-embedding/similarity", {"text_a": "!!!", "text_b": "???"}),
            ("/api/v1/entity-embedding/similarity", {"text_a": "token " * 5000, "text_b": "other " * 5000}),
            # EEAT boundary cases
            ("/api/v1/eeat/evaluate", {"content_text": ""}),
            ("/api/v1/eeat/evaluate", {"content_text": "   ", "published_date": "not-a-date"}),
            ("/api/v1/eeat/evaluate", {"content_text": "word " * 15000, "author_credentials": "wrong-type"}),
            ("/api/v1/eeat/author-audit", {"author_name": ""}),
            ("/api/v1/eeat/author-audit", {"author_name": "   ", "publications_count": -10}),
            ("/api/v1/eeat/author-audit", {"author_name": "A" * 50000, "same_as_links": 12345}),
            # GEO simulate boundary cases
            ("/api/v1/geo/simulate", {"query": "", "content": ""}),
            ("/api/v1/geo/simulate", {"query": "   ", "content": "   "}),
            ("/api/v1/geo/simulate", {"query": "seo " * 2000, "content": "fact " * 10000}),
            ("/api/v1/geo/simulate", {"query": "seo", "content": "text", "target_engine": "UNKNOWN_ENGINE"}),
        ],
    )
    def test_oversized_empty_and_wrong_type_fields_never_500(
        self, client: TestClient, endpoint: str, payload: dict[str, Any]
    ) -> None:
        resp = client.post(endpoint, json=payload)
        _assert_no_500_or_leak(resp, (200, 400, 404, 422))


class TestGetEndpointsAndErrorSanitization:
    @pytest.mark.parametrize("endpoint", ALL_WAVE4_GET_ENDPOINTS)
    def test_get_endpoints_return_200_with_extra_junk_query(
        self, client: TestClient, endpoint: str
    ) -> None:
        resp = client.get(endpoint, params={"junk": "x" * 2000, "bad": "\x00"})
        _assert_no_500_or_leak(resp, (200,))

    def test_internal_errors_never_leak_raw_exception_or_secrets(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal trace")

        monkeypatch.setattr(CWVEngine, "get_thresholds", staticmethod(_boom))
        monkeypatch.setattr(EnterpriseContentDecayEngine, "get_decay_standards", staticmethod(_boom))
        monkeypatch.setattr(entity_embedding_route.engine, "get_catalog", _boom)
        monkeypatch.setattr(EEATEngine, "get_benchmarks", staticmethod(_boom))
        monkeypatch.setattr(GeoSimulatorEngine, "get_guidelines", staticmethod(_boom))

        for endpoint in (
            "/api/v1/cwv/thresholds",
            "/api/v1/decay/standards",
            "/api/v1/entity-embedding/catalog",
            "/api/v1/eeat/benchmarks",
            "/api/v1/geo/guidelines",
        ):
            resp = client.get(endpoint)
            assert resp.status_code == 500, f"Expected 500 for {endpoint}, got {resp.status_code}"
            for marker in TRACEBACK_AND_SECRET_MARKERS:
                assert marker not in resp.text, f"Leaked {marker!r} in 500 from {endpoint}: {resp.text}"
            body = resp.json()
            assert isinstance(body.get("detail"), str) and body["detail"]
