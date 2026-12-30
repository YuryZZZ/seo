"""E2E parity and security verification for dashboard.html & local_preload on both FastAPI apps (TASK-183).

Exercises both `src.main:app` and `src.api.main:app` via FastAPI `TestClient` with
zero GCP credentials, zero paid API keys, and outbound `urllib.request.urlopen` blocked:
1. `GET /dashboard` & `GET /dashboard.html` -> HTTP 200 HTML, relaxed dashboard CSP, `nosniff`.
2. `GET /api/v1/profile` -> HTTP 200 zero-GCP local runtime profile JSON.
3. `GET /api/v1/local/costs-contracts/summary` -> HTTP 200 local summary JSON.
4. `GET /api/v1/local/preload/costs-contracts` -> HTTP 200 preloaded metadata JSON.
5. `POST /api/v1/local/preload/costs-contracts/blueprint` -> HTTP 200 deterministic blueprint,
   malformed IPv6 `own_domain` fallback (no 500), and HTTP 422 on invalid input.
"""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app as api_app
from src.api.routes.local_preload import DEFAULT_COSTS_CONTRACTS_DOMAIN
from src.main import app as cli_app
from src.middleware_security import RateLimitingMiddleware

BOTH_APPS = [
    pytest.param(cli_app, id="src.main:app"),
    pytest.param(api_app, id="src.api.main:app"),
]

CLOUD_ENV_STRIP = {
    "GCP_PROJECT": "",
    "GOOGLE_CLOUD_PROJECT": "",
    "GOOGLE_APPLICATION_CREDENTIALS": "",
    "DATABASE_URL": "",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "GEMINI_API_KEY": "",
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
def _clean_env_and_rate_limit() -> Any:
    _reset_rate_limiter(cli_app)
    _reset_rate_limiter(api_app)
    with (
        patch.dict(os.environ, CLOUD_ENV_STRIP, clear=False),
        patch("urllib.request.urlopen", side_effect=AssertionError("Outbound network call forbidden")),
    ):
        yield
    _reset_rate_limiter(cli_app)
    _reset_rate_limiter(api_app)


class TestDashboardAndLocalPreloadE2E:
    @pytest.mark.parametrize("target_app", BOTH_APPS)
    @pytest.mark.parametrize("path", ["/dashboard", "/dashboard.html"])
    def test_dashboard_routes_serve_html_with_relaxed_csp_and_security_headers(
        self, target_app: Any, path: str
    ) -> None:
        with TestClient(target_app) as client:
            resp = client.get(path)
        assert resp.status_code == 200
        assert "text/html" in resp.headers.get("content-type", "")
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("strict-transport-security") == "max-age=31536000; includeSubDomains"
        csp = resp.headers.get("content-security-policy", "")
        assert "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net" in csp
        assert "<!DOCTYPE html>" in resp.text or "<html" in resp.text.lower()
        assert "/api/v1/local/costs-contracts/summary" in resp.text

    @pytest.mark.parametrize("target_app", BOTH_APPS)
    def test_runtime_profile_endpoint_zero_gcp(self, target_app: Any) -> None:
        with TestClient(target_app) as client:
            resp = client.get("/api/v1/profile")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("content-security-policy") == "default-src 'self'"
        body = resp.json()
        assert isinstance(body["pid"], int) and body["pid"] > 0
        assert isinstance(body["threads"], int) and body["threads"] >= 1
        assert isinstance(body["cpu_percent"], (int, float))
        assert isinstance(body["memory_rss_mb"], (int, float))
        assert isinstance(body["psutil_available"], bool)

    @pytest.mark.parametrize("target_app", BOTH_APPS)
    def test_local_costs_contracts_summary_endpoint(self, target_app: Any) -> None:
        with TestClient(target_app) as client:
            resp = client.get("/api/v1/local/costs-contracts/summary")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("content-security-policy") == "default-src 'self'"
        body = resp.json()
        assert body["status"] == "ok"
        assert body["mode"] == "local"
        assert body["counts"]["clause_families"] == 8
        assert body["counts"]["service_child_page_types"] == 10
        assert body["counts"]["total_clause_signals"] > 0
        assert len(body["clause_families"]) == 8
        assert len(body["service_child_page_types"]) == 10
        assert "127.0.0.1" in body["local_services"]["search_silo_url"]
        assert "127.0.0.1" in body["local_services"]["waterfall_studio_url"]

    @pytest.mark.parametrize("target_app", BOTH_APPS)
    def test_local_preload_costs_contracts_endpoint(self, target_app: Any) -> None:
        with TestClient(target_app) as client:
            resp = client.get("/api/v1/local/preload/costs-contracts")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        body = resp.json()
        assert body["status"] == "ok"
        assert body["mode"] == "local"
        assert body["preset"]["id"] == "costs_contracts_uk"
        assert body["target_domain"] == DEFAULT_COSTS_CONTRACTS_DOMAIN
        assert len(body["clause_families"]) == 8
        assert len(body["service_child_page_types"]) == 10
        assert body["blueprint_matrix_count"] == 80
        assert body["counts"]["blueprint_matrix_count"] == 80
        assert body["blueprint_endpoint"] == "/api/v1/local/preload/costs-contracts/blueprint"
        assert isinstance(body["summary_artifact"], dict)

    @pytest.mark.parametrize("target_app", BOTH_APPS)
    def test_blueprint_endpoint_deterministic_and_validates_inputs(self, target_app: Any) -> None:
        payload = {
            "clause_family": "termination",
            "page_type": "overview",
            "location": "United Kingdom",
        }
        with TestClient(target_app) as client:
            r1 = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=payload)
            r2 = client.post("/api/v1/local/preload/costs-contracts/blueprint", json=payload)
            r_ipv6 = client.post(
                "/api/v1/local/preload/costs-contracts/blueprint",
                json={**payload, "own_domain": "http://[::1"},
            )
            r_bad_choice = client.post(
                "/api/v1/local/preload/costs-contracts/blueprint",
                json={"clause_family": "nonexistent_clause", "page_type": "bad_page"},
            )
            r_missing = client.post("/api/v1/local/preload/costs-contracts/blueprint", json={})

        assert r1.status_code == 200
        assert r2.status_code == 200
        b1 = r1.json()
        assert b1 == r2.json()
        assert b1["status"] == "ok"
        assert b1["mode"] == "local"
        assert b1["clause_family"] == "termination"
        assert b1["page_type"] == "overview"
        assert b1["own_domain"] == DEFAULT_COSTS_CONTRACTS_DOMAIN
        wf_tpl = b1["waterfall_payload_template"]
        assert wf_tpl["endpoint"] == "/v2/generate-masterpiece"
        assert wf_tpl["payload"]["dry_run"] is True
        assert wf_tpl["payload"]["upload_gcs"] is False

        # Malformed IPv6 own_domain must fall back cleanly to DEFAULT_COSTS_CONTRACTS_DOMAIN (never 500)
        assert r_ipv6.status_code == 200
        assert r_ipv6.json()["own_domain"] == DEFAULT_COSTS_CONTRACTS_DOMAIN

        # Invalid clause_family/page_type and missing required fields must return 422
        assert r_bad_choice.status_code == 422
        detail = r_bad_choice.json()["detail"]
        assert len(detail["errors"]) == 2
        assert "termination" in detail["valid_clause_families"]
        assert "overview" in detail["valid_page_types"]
        assert r_missing.status_code == 422

    def test_cross_app_exact_json_parity(self) -> None:
        bp_payload = {"clause_family": "sla_service_levels", "page_type": "pricing"}
        with TestClient(cli_app) as c_cli, TestClient(api_app) as c_api:
            assert c_cli.get("/api/v1/local/costs-contracts/summary").json() == c_api.get(
                "/api/v1/local/costs-contracts/summary"
            ).json()
            assert c_cli.get("/api/v1/local/preload/costs-contracts").json() == c_api.get(
                "/api/v1/local/preload/costs-contracts"
            ).json()
            assert c_cli.post("/api/v1/local/preload/costs-contracts/blueprint", json=bp_payload).json() == c_api.post(
                "/api/v1/local/preload/costs-contracts/blueprint", json=bp_payload
            ).json()
