"""Security middleware parity and 500 error-detail sanitization tests (TASK-160).

Verifies:
1. `src/api/main.py` mounts `SecurityHeadersMiddleware` and `RateLimitingMiddleware`
   with parity to `src/main.py` (headers, dashboard CSP, 429 rate limiting, sanitized
   global 500 handler).
2. Route handlers in `src/api/routes/{pseo,audit,validation,geo_optimizer,decay}.py`
   log internal exception details server-side and return generic sanitized 500 details
   without leaking paths, tracebacks, or secrets.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.job_store import get_job_store
from src.api.main import app as api_app
from src.api.schemas import JobResponse, RowPayloadResponse
from src.main import app as cli_serve_app
from src.middleware_security import RateLimitingMiddleware, SecurityHeadersMiddleware

LEAK_SENTINEL = "psycopg2.OperationalError: password=supersecret /var/secrets/db.key"
LEAK_FRAGMENTS = ("supersecret", "/var/secrets/db.key", "psycopg2")


def _find_middleware_instance(app: Any, target_cls: type) -> Any | None:
    """Walk Starlette's built middleware stack to locate a live middleware instance."""
    cur = getattr(app, "middleware_stack", None)
    visited: set[int] = set()
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        if isinstance(cur, target_cls):
            return cur
        cur = getattr(cur, "app", None)
    return None


def _reset_rate_limiter(app: Any) -> None:
    mw = _find_middleware_instance(app, RateLimitingMiddleware)
    if mw is not None:
        mw.clients.clear()


@pytest.fixture(autouse=True)
def _clean_rate_limit_buckets() -> Any:
    """Ensure rate-limit in-memory buckets start and end clean for every test."""
    _reset_rate_limiter(api_app)
    _reset_rate_limiter(cli_serve_app)
    yield
    _reset_rate_limiter(api_app)
    _reset_rate_limiter(cli_serve_app)


def _assert_sanitized_500(response: Any, expected_detail_substr: str, caplog: Any) -> None:
    assert response.status_code == 500
    body = response.json()
    detail = str(body.get("detail") or "")
    assert expected_detail_substr in detail
    for frag in LEAK_FRAGMENTS:
        assert frag not in response.text
    assert any(LEAK_SENTINEL in rec.getMessage() for rec in caplog.records)


class TestApiMainMiddlewareParity:
    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_both_apps_register_security_and_rate_limit_middleware(self, target_app: Any) -> None:
        classes = [m.cls for m in target_app.user_middleware]
        assert SecurityHeadersMiddleware in classes
        assert RateLimitingMiddleware in classes

        rl_entries = [m for m in target_app.user_middleware if m.cls is RateLimitingMiddleware]
        assert len(rl_entries) == 1
        assert rl_entries[0].kwargs.get("max_requests") == 100
        assert rl_entries[0].kwargs.get("window_seconds") == 60

    @pytest.mark.parametrize("target_app", [api_app, cli_serve_app])
    def test_security_headers_present_on_health_and_dashboard_csp(self, target_app: Any) -> None:
        with TestClient(target_app) as client:
            health_resp = client.get("/health")
            assert health_resp.status_code == 200
            assert health_resp.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
            assert health_resp.headers["X-Content-Type-Options"] == "nosniff"
            assert health_resp.headers["X-Frame-Options"] == "DENY"
            assert health_resp.headers["X-XSS-Protection"] == "1; mode=block"
            assert health_resp.headers["Content-Security-Policy"] == "default-src 'self'"

            dash_resp = client.get("/dashboard")
            assert dash_resp.status_code == 200
            assert "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net" in dash_resp.headers[
                "Content-Security-Policy"
            ]

    def test_api_app_rate_limiting_returns_429_when_exceeded(self) -> None:
        with TestClient(api_app) as client:
            # First request ensures middleware_stack is materialized
            assert client.get("/health").status_code == 200
            rl_mw = _find_middleware_instance(api_app, RateLimitingMiddleware)
            assert rl_mw is not None

            orig_max = rl_mw.max_requests
            orig_redis = rl_mw.redis_client
            try:
                rl_mw.redis_client = None
                rl_mw.clients.clear()
                rl_mw.max_requests = 2

                assert client.get("/health").status_code == 200
                assert client.get("/health").status_code == 200
                blocked = client.get("/health")
                assert blocked.status_code == 429
                assert blocked.json()["detail"] == "Too Many Requests"
            finally:
                rl_mw.max_requests = orig_max
                rl_mw.redis_client = orig_redis
                rl_mw.clients.clear()

    def test_api_app_global_500_handler_logs_and_sanitizes(self, caplog: Any) -> None:
        with patch("src.api.routes.health.get_runtime_profile", side_effect=RuntimeError(LEAK_SENTINEL)):
            with caplog.at_level("ERROR", logger="seo_api"):
                with TestClient(api_app, raise_server_exceptions=False) as client:
                    resp = client.get("/api/v1/profile")

        assert resp.status_code == 500
        data = resp.json()
        assert data["error"] == "Internal server error"
        assert data["detail"] == "Internal server error"
        assert data["timestamp"]
        for frag in LEAK_FRAGMENTS:
            assert frag not in resp.text
        assert any(LEAK_SENTINEL in rec.getMessage() for rec in caplog.records)


class TestRoute500ErrorSanitization:
    def test_pseo_bulk_sanitizes_500(self, caplog: Any) -> None:
        payload = {
            "templates": {
                "title_template": "Best {{ service }} in {{ city }}",
                "meta_description_template": "Top {{ service }}",
                "h1_template": "{{ service }} {{ city }}",
                "body_template": "Body for {{ service }}",
            },
            "dataset": [{"service": "Roofing", "city": "London"}],
        }
        with patch("src.api.routes.pseo.PSEOEngine.bulk_render", side_effect=RuntimeError(LEAK_SENTINEL)):
            with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.PSEO"):
                with TestClient(api_app) as client:
                    resp = client.post("/api/v1/pseo/bulk", json=payload)

        _assert_sanitized_500(resp, "Programmatic SEO bulk generation failed", caplog)

    def test_audit_routes_sanitize_500_and_preserve_400(self, caplog: Any) -> None:
        content_payload = {"topic": "enterprise seo", "content": "Valid sample content for audit testing."}
        with patch("src.api.routes.audit.ContentAuditEngine.audit_content", side_effect=RuntimeError(LEAK_SENTINEL)):
            with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Audit"):
                with TestClient(api_app) as client:
                    resp = client.post("/api/v1/audit/content", json=content_payload)
        _assert_sanitized_500(resp, "Internal audit error", caplog)

        with patch("src.api.routes.audit.ContentAuditEngine.audit_content", side_effect=ValueError("Invalid topic")):
            with TestClient(api_app) as client:
                bad_resp = client.post("/api/v1/audit/content", json=content_payload)
        assert bad_resp.status_code == 400
        assert "Invalid topic" in bad_resp.json()["detail"]

        job_id = uuid4()
        row = RowPayloadResponse(
            post_id=101,
            url_slug="sample-slug",
            schema_type="Article",
            post_title="Sample",
            post_content="Sample content body",
            seo_title="Sample SEO Title",
            meta_description="Sample meta description",
            focus_keyword="sample",
            canonical_url="https://example.com/sample",
        )
        store = get_job_store()
        store[job_id] = JobResponse(
            job_id=job_id,
            status="completed",
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            target_domain="example.com",
            result=row,
        )
        caplog.clear()
        with patch("src.api.routes.audit.ContentAuditEngine.audit_job", side_effect=RuntimeError(LEAK_SENTINEL)):
            with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Audit"):
                with TestClient(api_app) as client:
                    job_resp = client.get(f"/api/v1/jobs/{job_id}/audit")
        _assert_sanitized_500(job_resp, "Internal audit error", caplog)

    def test_validation_routes_sanitize_500(self, caplog: Any) -> None:
        with TestClient(api_app) as client:
            with patch("src.api.routes.validation._engine.audit_content", side_effect=RuntimeError(LEAK_SENTINEL)):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Validation"):
                    r1 = client.post("/api/v1/validation/audit", json={"content": "Sample content"})
            _assert_sanitized_500(r1, "Validation audit error", caplog)

            caplog.clear()
            with patch("src.api.routes.validation._engine.audit_single_gate", side_effect=RuntimeError(LEAK_SENTINEL)):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Validation"):
                    r2 = client.post("/api/v1/validation/gate/helpful_content", json={"content": "Sample content"})
            _assert_sanitized_500(r2, "Gate evaluation error", caplog)

            caplog.clear()
            with patch("src.api.routes.validation._engine.get_standards", side_effect=RuntimeError(LEAK_SENTINEL)):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Validation"):
                    r3 = client.get("/api/v1/validation/standards")
            _assert_sanitized_500(r3, "Standards retrieval error", caplog)

    def test_geo_optimizer_routes_sanitize_500(self, caplog: Any) -> None:
        with TestClient(api_app) as client:
            with patch(
                "src.api.routes.geo_optimizer.GeoOptimizerEngine.audit_content",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.GeoOptimizer"):
                    r1 = client.post("/api/v1/geo-optimizer/audit", json={"content": "Valid GEO audit content."})
            _assert_sanitized_500(r1, "Failed to execute GEO audit", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.geo_optimizer.GeoOptimizerEngine.synthesize_bluf",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.GeoOptimizer"):
                    r2 = client.post(
                        "/api/v1/geo-optimizer/synthesize-bluf",
                        json={"query": "What is GEO?", "key_facts": ["Direct factual answer."]},
                    )
            _assert_sanitized_500(r2, "Failed to synthesize BLUF block", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.geo_optimizer.GeoOptimizerEngine.audit_rag_chunks",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.GeoOptimizer"):
                    r3 = client.post(
                        "/api/v1/geo-optimizer/chunk-audit",
                        json={"content": "Valid chunk audit content."},
                    )
            _assert_sanitized_500(r3, "Failed to audit RAG chunk boundaries", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.geo_optimizer.GeoOptimizerEngine.get_benchmarks",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.GeoOptimizer"):
                    r4 = client.get("/api/v1/geo-optimizer/benchmarks")
            _assert_sanitized_500(r4, "Failed to retrieve GEO benchmarks catalog", caplog)

    def test_decay_routes_sanitize_500(self, caplog: Any) -> None:
        decay_audit_payload = {
            "pages": [
                {
                    "url": "https://example.com/decayed",
                    "title": "Decayed Page",
                    "content": "Outdated 2023 content.",
                    "focus_keyword": "decayed",
                    "last_modified_iso": "2024-01-15T12:00:00",
                    "current_30_clicks": 20,
                    "baseline_90_clicks": 300,
                }
            ]
        }
        refresh_strategy_payload = {
            "url": "https://example.com/decayed",
            "current_content": "Outdated 2023 content.",
            "focus_keyword": "decayed",
        }
        diff_payload = {
            "original_content": "Line A",
            "updated_content": "Line B",
        }
        legacy_refresh_payload = {
            "url": "https://example.com/blog/seo-trends-2024",
            "missing_lsi": ["AI Search"],
            "target_year": 2026,
        }

        with TestClient(api_app) as client:
            with patch(
                "src.api.routes.decay.EnterpriseContentDecayEngine.audit_decay",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r1 = client.post("/api/v1/decay/audit", json=decay_audit_payload)
            _assert_sanitized_500(r1, "Failed to execute decay audit", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.decay.EnterpriseContentDecayEngine.generate_refresh_strategy",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r2 = client.post("/api/v1/decay/refresh-strategy", json=refresh_strategy_payload)
            _assert_sanitized_500(r2, "Failed to generate content refresh strategy", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.decay.EnterpriseContentDecayEngine.compute_content_diff",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r3 = client.post("/api/v1/decay/diff", json=diff_payload)
            _assert_sanitized_500(r3, "Failed to compute content diff", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.decay.EnterpriseContentDecayEngine.get_decay_standards",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r4 = client.get("/api/v1/decay/standards")
            _assert_sanitized_500(r4, "Failed to retrieve decay standards", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.decay.ContentDecayAnalyzer.calculate_decay_score",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r5 = client.get("/api/v1/decay/queue")
            _assert_sanitized_500(r5, "Failed to retrieve decay queue", caplog)

            caplog.clear()
            with patch(
                "src.api.routes.decay.ContentRefreshStrategy.refresh_page_content",
                side_effect=RuntimeError(LEAK_SENTINEL),
            ):
                with caplog.at_level("ERROR", logger="SEO_GEO_Framework.Routes.Decay"):
                    r6 = client.post("/api/v1/decay/refresh", json=legacy_refresh_payload)
            _assert_sanitized_500(r6, "Failed to refresh content", caplog)
