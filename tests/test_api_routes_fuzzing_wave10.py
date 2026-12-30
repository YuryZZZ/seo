"""Malformed-input & fuzzing suite for Wave 10 Root API routes (TASK-248).

Fuzzes all 22 endpoints across 5 route modules via `TestClient(app, raise_server_exceptions=False)`:
  - `src/api/routes/framework.py` (2 endpoints)
  - `src/api/routes/geo_optimizer.py` (4 endpoints)
  - `src/api/routes/health.py` (4 endpoints)
  - `src/api/routes/jobs.py` (10+ endpoints: submit, batch, export, pool/stats, list, get/export/progress/events/stream/cancel/delete)
  - `src/api/routes/local_preload.py` (2 endpoints)

Covers:
  - Malformed JSON, empty bodies, invalid UTF-8 bytes, raw null bytes, wrong root JSON types
  - Non-finite JSON floats (`NaN`, `Infinity`, `-Infinity`) + strict RFC-8259 response parsing
  - Malformed URLs (broken IPv6, out-of-range/non-numeric ports, null bytes, CRLF, DEL, whitespace, javascript:)
  - Null-byte path payloads, invalid UUIDs, oversized strings, bad query params, wrong nested types
  - Sanitized error-detail guarantees (zero raw exception/secret/traceback leaks)

Strictly offline/local (zero GCP, zero external network, zero paid APIs, zero repo file writes).
"""

from __future__ import annotations

import json
import uuid
from typing import Any
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from src.api.geo_optimizer_engine import GeoOptimizerEngine
from src.api.main import app as api_app
from src.api.routes import framework as framework_route
from src.api.routes import health as health_route
from src.api.routes import jobs as jobs_route
from src.api.routes import local_preload as local_preload_route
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

ALL_WAVE10_POST_ENDPOINTS = (
    "/api/v1/framework/seo",
    "/api/v1/framework/seo/drafts",
    "/api/v1/geo-optimizer/audit",
    "/api/v1/geo-optimizer/synthesize-bluf",
    "/api/v1/geo-optimizer/chunk-audit",
    "/api/v1/jobs",
    "/api/v1/jobs/batch",
    "/api/v1/jobs/batch/export",
    "/api/v1/local/preload/costs-contracts/blueprint",
)

ALL_WAVE10_GET_ENDPOINTS = (
    "/api/v1/geo-optimizer/benchmarks",
    "/api/v1/profile",
    "/api/v1/health",
    "/api/v1/ready",
    "/api/v1/metrics",
    "/api/v1/jobs/pool/stats",
    "/api/v1/jobs",
    "/api/v1/local/preload/costs-contracts",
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


def _assert_no_500_or_leak(response: Any, allowed_statuses: tuple[int, ...] = (200, 201, 400, 404, 422)) -> None:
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
# 1. Malformed raw bodies across all 9 POST endpoints
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE10_POST_ENDPOINTS)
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
    ("/api/v1/framework/seo", b'{"topic":"commercial seo","target_keyword_count":NaN,"write_artifacts":false}'),
    ("/api/v1/framework/seo", b'{"topic":"commercial seo","target_topic_count":Infinity,"write_artifacts":false}'),
    ("/api/v1/geo-optimizer/synthesize-bluf", b'{"query":"what is geo","key_facts":["fact 1"],"word_limit":NaN}'),
    ("/api/v1/geo-optimizer/synthesize-bluf", b'{"query":"what is geo","key_facts":["fact 1"],"word_limit":Infinity}'),
    ("/api/v1/geo-optimizer/chunk-audit", b'{"content":"Short paragraph.","chunk_size_words":NaN}'),
    ("/api/v1/geo-optimizer/chunk-audit", b'{"content":"Short paragraph.","chunk_size_words":Infinity}'),
    (
        "/api/v1/jobs",
        b'{"topic":"Enterprise SEO Architecture","keywords":["seo"],"content_type":"blog","webhook":{"url":"https://example.com/hook","timeout_seconds":NaN}}',
    ),
    (
        "/api/v1/jobs",
        b'{"topic":"Enterprise SEO Architecture","keywords":["seo"],"content_type":"blog","webhook":{"url":"https://example.com/hook","timeout_seconds":Infinity}}',
    ),
    (
        "/api/v1/jobs/batch",
        b'{"jobs":[{"topic":"Enterprise SEO Architecture","keywords":["seo"],"content_type":"blog","webhook":{"url":"https://example.com/hook","timeout_seconds":Infinity}}]}',
    ),
    (
        "/api/v1/local/preload/costs-contracts/blueprint",
        b'{"clause_family":"termination","page_type":"overview","location":NaN}',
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
# 3. Malformed URLs & null-byte paths across framework, geo_optimizer, jobs, local_preload
# ==============================================================================


@pytest.mark.parametrize("bad_url", MALFORMED_URLS)
def test_malformed_urls_across_wave10_routes(client: TestClient, bad_url: str) -> None:
    # geo-optimizer audit
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/geo-optimizer/audit",
            json={"content": "Empirical study: 82% of queries favor BLUF answers.", "url": bad_url},
        )
    )

    # local_preload blueprint own_domain normalization (must never leak port 99999 or crash)
    resp_bp = client.post(
        "/api/v1/local/preload/costs-contracts/blueprint",
        json={"clause_family": "termination", "page_type": "overview", "own_domain": bad_url},
    )
    _assert_no_500_or_leak(resp_bp, allowed_statuses=(200, 400, 422))
    if resp_bp.status_code == 200:
        assert ":99999" not in resp_bp.json()["own_domain"]
        assert "\x00" not in resp_bp.json()["own_domain"]

    # framework (in-memory only, write_artifacts=False, enable_live=False)
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/framework/seo",
            json={
                "topic": "commercial contracts",
                "base_url": bad_url,
                "enable_live": False,
                "write_artifacts": False,
                "include_framework": False,
            },
        )
    )

    # jobs webhook URL validation (SSRF / malformed URL must be rejected cleanly, never 500)
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/jobs",
            json={
                "topic": "Enterprise Technical SEO Architecture",
                "keywords": ["technical seo"],
                "content_type": "blog",
                "webhook": {"url": bad_url},
            },
        ),
        allowed_statuses=(400, 422),
    )


def test_framework_null_byte_paths_rejected_without_500(client: TestClient) -> None:
    resp_fw = client.post(
        "/api/v1/framework/seo",
        json={
            "topic": "commercial contracts",
            "write_artifacts": True,
            "enable_live": False,
            "output_json": "bad\x00path.json",
            "output_md": "bad\x00path.md",
        },
    )
    _assert_no_500_or_leak(resp_fw, allowed_statuses=(400, 422))

    resp_dr = client.post(
        "/api/v1/framework/seo/drafts",
        json={
            "topic": "commercial contracts",
            "enable_live": False,
            "package_json": "bad\x00package.json",
            "output_root": "bad\x00root",
        },
    )
    _assert_no_500_or_leak(resp_dr, allowed_statuses=(400, 422))


# ==============================================================================
# 4. Jobs UUID / path / query fuzzing + Health / Metrics fuzzing + Oversized inputs
# ==============================================================================


def test_jobs_invalid_uuids_missing_ids_and_bad_queries_never_500(client: TestClient) -> None:
    missing_uuid = str(uuid.uuid4())
    for bad_id in ("not-a-uuid", "12345", "00000000-0000-0000-0000-00000000000g", "%00"):
        _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{bad_id}"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{bad_id}/export"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{bad_id}/progress"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{bad_id}/events"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{bad_id}/stream"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.post(f"/api/v1/jobs/{bad_id}/cancel"), allowed_statuses=(400, 404, 422))
        _assert_no_500_or_leak(client.delete(f"/api/v1/jobs/{bad_id}"), allowed_statuses=(400, 404, 422))

    # Valid UUIDs that don't exist -> clean 404 across all per-job endpoints
    _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{missing_uuid}"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{missing_uuid}/export?format=json"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{missing_uuid}/progress"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{missing_uuid}/events"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.get(f"/api/v1/jobs/{missing_uuid}/stream"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.post(f"/api/v1/jobs/{missing_uuid}/cancel"), allowed_statuses=(404,))
    _assert_no_500_or_leak(client.delete(f"/api/v1/jobs/{missing_uuid}"), allowed_statuses=(404,))
    _assert_no_500_or_leak(
        client.post("/api/v1/jobs/batch/export", json={"job_ids": [missing_uuid], "format": "json"}),
        allowed_statuses=(404,),
    )

    # Invalid query params on GET /api/v1/jobs
    _assert_no_500_or_leak(client.get("/api/v1/jobs?limit=99999&offset=-5"), allowed_statuses=(422,))
    _assert_no_500_or_leak(client.get("/api/v1/jobs?limit=NaN"), allowed_statuses=(422,))


def test_oversized_and_blank_inputs_across_wave10_routes(client: TestClient) -> None:
    huge = "empirical " * 8_000
    _assert_no_500_or_leak(client.post("/api/v1/geo-optimizer/audit", json={"content": huge}))
    _assert_no_500_or_leak(client.post("/api/v1/geo-optimizer/audit", json={"content": "   "}), allowed_statuses=(400, 422))
    _assert_no_500_or_leak(
        client.post("/api/v1/geo-optimizer/synthesize-bluf", json={"query": "   ", "key_facts": ["a"]}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post("/api/v1/geo-optimizer/chunk-audit", json={"content": "   "}),
        allowed_statuses=(400, 422),
    )
    _assert_no_500_or_leak(
        client.post(
            "/api/v1/local/preload/costs-contracts/blueprint",
            json={"clause_family": "unknown_family", "page_type": "unknown_type"},
        ),
        allowed_statuses=(422,),
    )


# ==============================================================================
# 5. All 8 GET endpoints with junk query params
# ==============================================================================


@pytest.mark.parametrize("endpoint", ALL_WAVE10_GET_ENDPOINTS)
def test_get_endpoints_return_200_valid_json_with_fuzz_query(client: TestClient, endpoint: str) -> None:
    resp = client.get(f"{endpoint}?fuzz=%00&x=NaN")
    _assert_no_500_or_leak(resp, allowed_statuses=(200,))
    assert resp.headers.get("x-content-type-options") == "nosniff"


# ==============================================================================
# 6. Sanitized 500 & error-detail guarantees (zero raw secret / traceback leaks)
# ==============================================================================


def test_sanitized_error_details_across_wave10_route_modules(client: TestClient) -> None:
    secret_exc = RuntimeError("DB_PASSWORD=SUPER_SECRET_TOKEN_999 internal failure")

    # 1. geo_optimizer
    with mock.patch.object(GeoOptimizerEngine, "audit_content", side_effect=secret_exc):
        resp_geo = client.post("/api/v1/geo-optimizer/audit", json={"content": "Valid empirical content."})
    assert resp_geo.status_code == 500
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in resp_geo.text

    # 2. framework
    with mock.patch.object(
        framework_route.KeywordResearcher,
        "build_seo_template_framework",
        side_effect=secret_exc,
    ):
        resp_fw = client.post(
            "/api/v1/framework/seo",
            json={"topic": "commercial contracts", "enable_live": False, "write_artifacts": False},
        )
    assert resp_fw.status_code == 500
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in resp_fw.text

    # 3. health /metrics semantic_similarity_error must not leak raw secrets
    fake_vs_mod = mock.MagicMock()
    fake_vs_mod.VectorSearchEngine.side_effect = secret_exc
    with mock.patch.dict("sys.modules", {"src.ml.vector_search": fake_vs_mod, "ml.vector_search": fake_vs_mod}):
        resp_m = client.get("/api/v1/metrics?target=seo&reference=geo")
    assert resp_m.status_code == 200
    for marker in TRACEBACK_AND_SECRET_MARKERS:
        assert marker not in resp_m.text, f"Leaked {marker!r} in /api/v1/metrics: {resp_m.text}"
