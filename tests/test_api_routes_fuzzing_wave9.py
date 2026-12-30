"""Malformed-input & fuzzing suite for Root API routes — Wave 9 (TASK-247).

Fuzzes all 25 endpoints across 5 route modules via
``TestClient(..., raise_server_exceptions=False)``:
  1. src/api/routes/ab_testing.py (5 endpoints: POST '', GET '', GET /{id}, POST /{id}/metrics, POST /{id}/evaluate)
  2. src/api/routes/agents.py (5 endpoints: GET /agents, GET/reset/disable/enable /{agent_name})
  3. src/api/routes/audit.py (3 endpoints: POST /audit/content, GET /jobs/{id}/audit, GET /audit/rules)
  4. src/api/routes/automation.py (6 endpoints: GET /stats, GET /fields, POST /execute/{field,phase,all}, POST /cache/clear)
  5. src/api/routes/cwv_rum.py (6 endpoints: POST /{audit-interaction,audit,audit-loaf,aggregate}, GET /{standards,snippet})

Verifies:
- Zero HTTP 5xx crashes on malformed JSON, invalid UTF-8, null bytes, wrong root
  types, non-finite JSON floats (`NaN`/`Infinity`/`-Infinity`), broken IPv6/port/
  control-char URLs, oversized payloads, invalid path parameters, and junk GET queries.
- Strict RFC-8259 JSON responses (no NaN/Infinity tokens).
- `ab_testing.py` rejects non-finite/out-of-range `traffic_split` and non-finite
  `rollback_threshold` with HTTP 422 (preventing 500 crash & store poisoning).
- `cwv_rum.py` rejects non-finite floats across all 4 POST endpoints with HTTP 422.
- Sanitized 500 responses never leak secrets, internal paths, or Python tracebacks.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import copy
import json
import logging
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.audit_engine import ContentAuditEngine
from src.api.cwv_rum_engine import CwvRumEngine
from src.api.exceptions import register_exception_handlers
from src.api.main import app as api_app
from src.api.routes import ab_testing as ab_routes
from src.api.routes import agents as agents_routes
from src.api.routes import cwv_rum as cwv_rum_routes
from src.middleware_security import RateLimitingMiddleware

TRACEBACK_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "ValueError:",
    "KeyError:",
    "TypeError:",
)
LEAK_SENTINEL = "sqlalchemy.OperationalError: token=sk-live-wave9-secret /var/secrets/api.key"
LEAK_FRAGMENTS = ("sk-live-wave9-secret", "/var/secrets/api.key", "sqlalchemy.OperationalError")

MAIN_APP_POST_ENDPOINTS = (
    "/api/v1/ab-test",
    "/api/v1/ab-test/nonexistent-test/metrics",
    "/api/v1/audit/content",
    "/api/v1/automation/execute/field",
    "/api/v1/automation/execute/phase",
    "/api/v1/automation/execute/all",
)

CWV_RUM_POST_ENDPOINTS = (
    "/api/v1/cwv-rum/audit-interaction",
    "/api/v1/cwv-rum/audit",
    "/api/v1/cwv-rum/audit-loaf",
    "/api/v1/cwv-rum/aggregate",
)

MALFORMED_RAW_BODIES = (
    ("truncated_json", b"{bad json"),
    ("empty_body", b""),
    ("null_literal", b"null"),
    ("list_literal", b"[]"),
    ("int_literal", b"42"),
    ("str_literal", b'"not-an-object"'),
    ("empty_object", b"{}"),
    ("raw_null_byte", b'{"a": "\x00"}'),
    ("invalid_utf8", b'\xff\xfe{"content": "bad"}'),
)

MALFORMED_URLS = (
    "http://[::1",
    "https://[::1:99999/path",
    "http://example.com:99999/page",
    "http://example.com:abc/page",
    "https://example.com/\x00evil",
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
def _isolate_state_and_rate_limiter() -> Any:
    _reset_rate_limiter(api_app)
    orig_ab = dict(ab_routes._ab_tests_store)
    orig_agents = copy.deepcopy(agents_routes.AGENTS_REGISTRY)
    yield
    ab_routes._ab_tests_store.clear()
    ab_routes._ab_tests_store.update(orig_ab)
    agents_routes.AGENTS_REGISTRY.clear()
    agents_routes.AGENTS_REGISTRY.update(orig_agents)
    _reset_rate_limiter(api_app)


@pytest.fixture(scope="module")
def client() -> Any:
    with TestClient(api_app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def cwv_rum_client() -> Any:
    mini = FastAPI()
    register_exception_handlers(mini)
    mini.include_router(cwv_rum_routes.router)
    with TestClient(mini, raise_server_exceptions=False) as test_client:
        yield test_client


def _strict_parse_json(text: str) -> Any:
    def _reject_const(tok: str) -> Any:
        raise AssertionError(f"Non-RFC8259 JSON constant in response: {tok}")

    return json.loads(text, parse_constant=_reject_const)


def _assert_no_500_or_leak(
    response: Any,
    allowed_statuses: tuple[int, ...] = (200, 201, 400, 404, 422),
    *,
    expect_json: bool = True,
) -> Any:
    assert response.status_code < 500, f"Unexpected 5xx ({response.status_code}): {response.text[:300]}"
    assert response.status_code in allowed_statuses, (
        f"Unexpected status {response.status_code} (expected {allowed_statuses}): {response.text[:300]}"
    )
    for marker in TRACEBACK_MARKERS:
        assert marker not in response.text
    if expect_json:
        return _strict_parse_json(response.text)
    return response.text


class TestWave9MalformedRawBodies:
    @pytest.mark.parametrize("endpoint", MAIN_APP_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_main_app_post_endpoints_never_500_on_malformed_body(
        self, client: TestClient, endpoint: str, case_name: str, raw_body: bytes
    ) -> None:
        resp = client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        # /automation/execute/all has all optional fields so {} can return 200
        allowed = (200, 400, 404, 422) if endpoint.endswith("/execute/all") and case_name == "empty_object" else (400, 404, 422)
        _assert_no_500_or_leak(resp, allowed)

    @pytest.mark.parametrize("endpoint", CWV_RUM_POST_ENDPOINTS)
    @pytest.mark.parametrize("case_name,raw_body", MALFORMED_RAW_BODIES)
    def test_cwv_rum_post_endpoints_never_500_on_malformed_body(
        self, cwv_rum_client: TestClient, endpoint: str, case_name: str, raw_body: bytes
    ) -> None:
        resp = cwv_rum_client.post(
            endpoint,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        # LoafAuditRequest defaults frames=[] so `{}` returns clean HTTP 200
        allowed = (200, 400, 422) if endpoint.endswith("/audit-loaf") and case_name == "empty_object" else (400, 422)
        _assert_no_500_or_leak(resp, allowed)


class TestWave9NonFiniteFloatFuzz:
    @pytest.mark.parametrize("bad_split", ["NaN", "Infinity", "-Infinity", "-0.5", "1.5"])
    def test_ab_testing_rejects_non_finite_and_out_of_range_traffic_split(
        self, client: TestClient, bad_split: str
    ) -> None:
        raw = (
            '{"test_id": "fuzz-split", "url_pattern": "/blog/.*", '
            '"variant_a_title": "A", "variant_b_title": "B", '
            '"variant_a_meta": "MA", "variant_b_meta": "MB", '
            f'"traffic_split": {bad_split}}}'
        )
        resp = client.post(
            "/api/v1/ab-test",
            content=raw.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        _assert_no_500_or_leak(resp, (422,))
        assert "fuzz-split" not in ab_routes._ab_tests_store

    @pytest.mark.parametrize("bad_thresh", ["NaN", "Infinity", "-Infinity", "not-a-float"])
    def test_ab_testing_evaluate_rejects_non_finite_rollback_threshold(
        self, client: TestClient, bad_thresh: str
    ) -> None:
        create_resp = client.post(
            "/api/v1/ab-test",
            json={
                "test_id": "fuzz-eval-test",
                "url_pattern": "/blog/.*",
                "variant_a_title": "A",
                "variant_b_title": "B",
                "variant_a_meta": "MA",
                "variant_b_meta": "MB",
                "traffic_split": 0.5,
            },
        )
        assert create_resp.status_code == 201

        resp = client.post(f"/api/v1/ab-test/fuzz-eval-test/evaluate?rollback_threshold={bad_thresh}")
        _assert_no_500_or_leak(resp, (422,))

    @pytest.mark.parametrize(
        "endpoint,raw_json",
        [
            (
                "/api/v1/cwv-rum/audit-interaction",
                '{"interaction": {"interaction_id": "ix1", "event_type": "click", '
                '"subpart_timings": {"input_delay_ms": Infinity, "processing_duration_ms": 50.0, '
                '"presentation_delay_ms": 10.0, "total_duration_ms": Infinity, '
                '"dominant_subpart": "processing_duration"}}}',
            ),
            (
                "/api/v1/cwv-rum/audit",
                '{"url": "https://example.com/", "interaction_samples": [{"interaction_id": "ix1", '
                '"event_type": "click", "subpart_timings": {"input_delay_ms": NaN, '
                '"processing_duration_ms": 50.0, "presentation_delay_ms": 10.0, '
                '"total_duration_ms": 60.0, "dominant_subpart": "processing_duration"}}]}',
            ),
            (
                "/api/v1/cwv-rum/audit",
                '{"url": "https://example.com/", "interaction_samples": [{"interaction_id": "ix1", '
                '"event_type": "click", "subpart_timings": {"input_delay_ms": Infinity, '
                '"processing_duration_ms": 50.0, "presentation_delay_ms": 10.0, '
                '"total_duration_ms": Infinity, "dominant_subpart": "processing_duration"}}]}',
            ),
            (
                "/api/v1/cwv-rum/audit-loaf",
                '{"frames": [{"frame_duration_ms": Infinity, "blocking_duration_ms": 100.0, '
                '"style_and_layout_duration_ms": 10.0, "render_start_delay_ms": 5.0, "scripts": []}]}',
            ),
            (
                "/api/v1/cwv-rum/aggregate",
                '{"beacons": [{"metric_name": "INP", "value": Infinity, "page_url": "https://example.com/"}]}',
            ),
            (
                "/api/v1/cwv-rum/aggregate",
                '{"beacons": [{"metric_name": "LCP", "value": NaN, "page_url": "https://example.com/"}]}',
            ),
        ],
    )
    def test_cwv_rum_all_four_post_endpoints_reject_non_finite_floats_with_422(
        self, cwv_rum_client: TestClient, endpoint: str, raw_json: str
    ) -> None:
        resp = cwv_rum_client.post(
            endpoint,
            content=raw_json.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        _assert_no_500_or_leak(resp, (422,))


class TestWave9MalformedUrlsPathsAndOversized:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_malformed_urls_across_ab_audit_automation_and_cwv_rum(
        self, client: TestClient, cwv_rum_client: TestClient, bad_url: str
    ) -> None:
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/audit/content",
                json={"content": "Valid SEO content for audit.", "canonical_url": bad_url, "focus_keyword": "seo"},
            )
        )
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/automation/execute/field",
                json={"field_id": "001", "context": {"url": bad_url, "title": "SEO Title"}},
            )
        )
        _assert_no_500_or_leak(
            cwv_rum_client.post(
                "/api/v1/cwv-rum/audit",
                json={
                    "url": bad_url,
                    "interaction_samples": [
                        {
                            "interaction_id": "ix-1",
                            "event_type": "click",
                            "subpart_timings": {
                                "input_delay_ms": 20.0,
                                "processing_duration_ms": 50.0,
                                "presentation_delay_ms": 15.0,
                                "total_duration_ms": 85.0,
                                "dominant_subpart": "processing_duration",
                            },
                        }
                    ],
                },
            )
        )
        _assert_no_500_or_leak(
            cwv_rum_client.post(
                "/api/v1/cwv-rum/aggregate",
                json={"beacons": [{"metric_name": "INP", "value": 120.0, "page_url": bad_url}]},
            )
        )

    def test_ab_testing_lifecycle_invalid_ids_and_oversized(self, client: TestClient) -> None:
        _assert_no_500_or_leak(client.get("/api/v1/ab-test?junk=1&bad=%00"), (200,))
        _assert_no_500_or_leak(client.get("/api/v1/ab-test/missing%00id"), (404,))
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/ab-test/missing%00id/metrics",
                json={"impressions_a": 10, "clicks_a": 1, "impressions_b": 10, "clicks_b": 2},
            ),
            (404,),
        )
        _assert_no_500_or_leak(client.post("/api/v1/ab-test/missing%00id/evaluate"), (404,))

        # Oversized titles/meta with special chars must still return valid JSON
        _assert_no_500_or_leak(
            client.post(
                "/api/v1/ab-test",
                json={
                    "test_id": "oversized-ab",
                    "url_pattern": "[unclosed-regex",
                    "variant_a_title": "A" * 10000,
                    "variant_b_title": "B" * 10000,
                    "variant_a_meta": "MA\x00" * 100,
                    "variant_b_meta": "MB\x00" * 100,
                    "traffic_split": 0.5,
                },
            ),
            (201, 400, 422),
        )

    def test_agents_and_audit_and_automation_path_and_get_fuzz(
        self, client: TestClient, cwv_rum_client: TestClient
    ) -> None:
        # agents endpoints
        _assert_no_500_or_leak(client.get("/api/v1/agents?junk=%00&x=NaN"), (200,))
        for bad_agent in ("nonexistent", "bad%00agent", "A" * 300):
            _assert_no_500_or_leak(client.get(f"/api/v1/agents/{bad_agent}"), (404,))
            _assert_no_500_or_leak(client.post(f"/api/v1/agents/{bad_agent}/reset"), (404,))
            _assert_no_500_or_leak(client.post(f"/api/v1/agents/{bad_agent}/disable"), (404,))
            _assert_no_500_or_leak(client.post(f"/api/v1/agents/{bad_agent}/enable"), (404,))

        # audit GET endpoints
        _assert_no_500_or_leak(client.get("/api/v1/audit/rules?junk=%00"), (200,))
        _assert_no_500_or_leak(client.get("/api/v1/jobs/not-a-uuid/audit"), (422,))
        _assert_no_500_or_leak(client.get("/api/v1/jobs/00000000-0000-0000-0000-000000000000/audit"), (404,))

        # automation endpoints
        _assert_no_500_or_leak(client.get("/api/v1/automation/stats?junk=%00"), (200,))
        _assert_no_500_or_leak(client.get("/api/v1/automation/fields?junk=%00"), (200,))
        _assert_no_500_or_leak(
            client.post("/api/v1/automation/execute/field", json={"field_id": "nonexistent\x00", "context": {}}),
            (404,),
        )
        _assert_no_500_or_leak(
            client.post("/api/v1/automation/execute/phase", json={"phase": -1, "context": {}}),
            (422,),
        )
        _assert_no_500_or_leak(
            client.post("/api/v1/automation/execute/all", json={"field_ids": ["001"], "context": {"url": "http://[::1"}}),
            (200,),
        )
        _assert_no_500_or_leak(client.post("/api/v1/automation/cache/clear"), (200,))

        # cwv_rum GET endpoints
        _assert_no_500_or_leak(cwv_rum_client.get("/api/v1/cwv-rum/standards?junk=%00"), (200,))
        _assert_no_500_or_leak(
            cwv_rum_client.get("/api/v1/cwv-rum/snippet?junk=%00"),
            (200,),
            expect_json=False,
        )


class TestWave9Sanitized500Guarantees:
    def test_wave9_modules_sanitize_unexpected_500_without_leaking_secrets(
        self, client: TestClient, cwv_rum_client: TestClient, caplog: Any
    ) -> None:
        caplog.set_level(logging.ERROR)

        # 1. audit
        with patch.object(ContentAuditEngine, "audit_content", side_effect=RuntimeError(LEAK_SENTINEL)):
            r1 = client.post("/api/v1/audit/content", json={"content": "Sample text"})
        assert r1.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r1.text

        # 2. ab_testing (global sanitized 500 handler)
        with patch.object(
            ab_routes.CloudflareWorkerGenerator, "generate", side_effect=RuntimeError(LEAK_SENTINEL)
        ):
            r2 = client.post(
                "/api/v1/ab-test",
                json={
                    "test_id": "crash-ab",
                    "url_pattern": "/.*",
                    "variant_a_title": "A",
                    "variant_b_title": "B",
                    "variant_a_meta": "MA",
                    "variant_b_meta": "MB",
                    "traffic_split": 0.5,
                },
            )
        assert r2.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r2.text

        # 3. automation (global sanitized 500 handler on /execute/phase)
        with patch.object(
            ab_routes, "_ab_tests_store", ab_routes._ab_tests_store
        ), patch(
            "src.api.routes.automation._get_orchestrator",
            side_effect=RuntimeError(LEAK_SENTINEL),
        ):
            r3 = client.post("/api/v1/automation/execute/phase", json={"phase": 1, "context": {}})
        assert r3.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r3.text

        # 4. cwv_rum
        with patch.object(CwvRumEngine, "get_standards_catalog", side_effect=RuntimeError(LEAK_SENTINEL)):
            r4 = cwv_rum_client.get("/api/v1/cwv-rum/standards")
        assert r4.status_code == 500
        for frag in LEAK_FRAGMENTS:
            assert frag not in r4.text
