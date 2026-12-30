"""Offline malformed-input & fuzzing test suite for Search Silo FastAPI endpoints (TASK-246).

Uses `TestClient(search_silo.api.app, raise_server_exceptions=False)` with:
- Isolated temporary SQLite database & briefs directory (`tmp_path`) — zero state pollution.
- Blocked outbound network (`urllib.request.urlopen`, `OpenerDirector.open`, `socket.create_connection`)
  — guaranteed zero external network / zero GCP / zero paid APIs.
- Canary `SEARCH_SILO_API_TOKEN` & secret-leak assertions verifying zero HTTP 500s,
  zero raw tracebacks, zero secret leaks, and strict RFC-8259 JSON responses.

Run with bare pytest (`PYTHONPATH` unset):
    python -m pytest search-silo/tests/test_search_silo_api_fuzzing.py -q
"""

from __future__ import annotations

import json
import os
import socket
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from search_silo import api as silo_api
from search_silo.errors import ProviderError

CANARY_TOKEN = "fuzz-canary-silo-token-987654321"
TRACEBACK_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "site-packages",
    "search_silo/api.py",
    "search_silo\\api.py",
    CANARY_TOKEN,
)

# All 16 POST endpoints in search_silo.api.app
ALL_POST_ENDPOINTS: tuple[str, ...] = (
    "/research",
    "/briefs",
    "/import/gsc",
    "/import/bing",
    "/volumes",
    "/serp-features",
    "/backlinks",
    "/ai/citations",
    "/silo/providers/keys",
    "/silo/providers/oauth-client",
    "/silo/providers/oauth-popup",
    "/silo/providers/test",
    "/silo/budgets",
    "/silo/map",
    "/silo/generate-page",
    "/silo/chat",
)

MALFORMED_RAW_BODIES: tuple[tuple[str, bytes, str], ...] = (
    ("empty_body", b"", "application/json"),
    ("truncated_json", b'{"own_domain": "example.com"', "application/json"),
    ("invalid_utf8", b"\xff\xfe\xfd", "application/json"),
    ("raw_null_byte", b'{"own_domain": "ex\x00ample.com"}', "application/json"),
    ("root_list", b"[1, 2, 3]", "application/json"),
    ("root_string", b'"just-a-string"', "application/json"),
    ("root_number", b"12345", "application/json"),
    ("root_null", b"null", "application/json"),
    ("wrong_content_type", b"plain text not json", "text/plain"),
)

MALFORMED_DOMAINS: tuple[str, ...] = (
    "",
    "   ",
    "http://[::1",
    "[::1]:8080",
    "../etc/passwd",
    "evil..example.com",
    "-leading.example.com",
    ".leadingdot.example.com",
    "bad\x00domain.com",
    "bad\r\ndomain.com",
    "javascript:alert(1)",
    "a" * 300 + ".com",
)

MALFORMED_URLS: tuple[str, ...] = (
    "",
    "   ",
    "http://[::1",
    "http://example.com:99999/page",
    "http://example.com:abc/page",
    "javascript:alert(1)",
    "file:///etc/passwd",
    "ftp://example.com/resource",
    "https://example.com/\x00bad",
    "https://example.com/\r\nX-Injected: 1",
    "https://" + ("a" * 2100) + ".example.com",
)


def _assert_safe_response(resp: Any, *, allow_502_503: bool = True) -> None:
    """Assert zero HTTP 500s, zero raw tracebacks/secret leaks, and valid strict JSON when JSON."""
    assert resp.status_code != 500, (
        f"Unexpected HTTP 500 on {resp.request.method} {resp.request.url}: {resp.text[:400]!r}"
    )
    if not allow_502_503:
        assert resp.status_code < 500, (
            f"Unexpected 5xx ({resp.status_code}) on {resp.request.method} {resp.request.url}: {resp.text[:400]!r}"
        )
    text = resp.text or ""
    for marker in TRACEBACK_MARKERS:
        assert marker not in text, (
            f"Sensitive/traceback marker {marker!r} leaked in response ({resp.status_code}) "
            f"on {resp.request.method} {resp.request.url}: {text[:400]!r}"
        )
    ctype = (resp.headers.get("content-type") or "").lower()
    if "application/json" in ctype and text.strip():
        def _reject_non_finite(tok: str) -> Any:
            raise ValueError(f"Non-finite JSON token {tok!r} in response")

        json.loads(text, parse_constant=_reject_non_finite)


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide an offline, isolated TestClient with temp SQLite DB, temp briefs dir, and blocked network."""
    db_path = tmp_path / "search_silo_fuzz.db"
    briefs_dir = tmp_path / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)

    # Strip any cloud/paid env vars and isolate storage to tmp_path
    for key in (
        "DATABASE_URL",
        "GCP_PROJECT",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_QUOTA_PROJECT",
        "CLOUDSDK_CORE_PROJECT",
        "VERTEX_PROJECT",
        "VERTEX_LOCATION",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "SERPER_API_KEY",
        "SERPAPI_KEY",
        "BRAVE_SEARCH_API_KEY",
        "DATAFORSEO_LOGIN",
        "DATAFORSEO_PASSWORD",
        "BING_WEBMASTER_API_KEY",
        "LANGFLOW_URL",
        "DEFAULT_LANGFLOW_FLOW_ID",
        "STATELESS_LLM_PROXY_API_KEY",
        "STATELESS_LLM_PROXY_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "BING_CLIENT_ID",
        "BING_CLIENT_SECRET",
        "OAUTH_BROKER_URL",
        "OAUTH_BROKER_BASE_URL",
        "GCS_BRIEF_BUCKET",
        "GCS_BRIEF_UPLOAD",
        "SEARCH_SILO_ENV",
        "K_SERVICE",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("SEARCH_SILO_DB", str(db_path))
    monkeypatch.setenv("SEARCH_SILO_BRIEFS_DIR", str(briefs_dir))
    monkeypatch.setenv("SEARCH_SILO_API_TOKEN", CANARY_TOKEN)
    monkeypatch.setenv("SESSION_SECRET_KEY", "fuzz-session-secret-0123456789abcdef")
    monkeypatch.setattr(silo_api.reg.gemini, "is_configured", lambda: False)

    # Guarantee ZERO external network calls
    def _blocked_network(*args: Any, **kwargs: Any) -> Any:
        raise ProviderError("offline_fuzz_guard", None, "External network blocked in offline fuzz suite")

    def _blocked_socket_connect(address: Any, *args: Any, **kwargs: Any) -> Any:
        host = address[0] if isinstance(address, tuple) and address else ""
        if str(host) in ("127.0.0.1", "localhost", "::1"):
            return orig_create_connection(address, *args, **kwargs)
        raise OSError(f"External socket connection to {host!r} blocked in offline fuzz suite")

    orig_create_connection = socket.create_connection
    monkeypatch.setattr(urllib.request, "urlopen", _blocked_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _blocked_network)
    monkeypatch.setattr(socket, "create_connection", _blocked_socket_connect)

    return TestClient(silo_api.app, raise_server_exceptions=False)


def _auth_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    hdrs = {"X-Silo-Token": CANARY_TOKEN}
    if extra:
        hdrs.update(extra)
    return hdrs


class TestSearchSiloPublicAndAuthEndpointsFuzz:
    def test_public_health_and_studio_ui_return_200_and_never_leak_token(
        self, isolated_client: TestClient
    ) -> None:
        r_health = isolated_client.get("/health")
        _assert_safe_response(r_health, allow_502_503=False)
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}

        r_ui = isolated_client.get("/")
        _assert_safe_response(r_ui, allow_502_503=False)
        assert r_ui.status_code == 200
        assert "text/html" in r_ui.headers.get("content-type", "").lower()

        r_cfg = isolated_client.get("/ui/config")
        _assert_safe_response(r_cfg, allow_502_503=False)
        assert r_cfg.status_code == 200

    def test_unauthenticated_and_malformed_auth_headers_rejected_cleanly(
        self, isolated_client: TestClient
    ) -> None:
        bad_headers_list = [
            {},
            {"X-Silo-Token": ""},
            {"X-Silo-Token": "wrong-token"},
            {"Authorization": "Bearer wrong-token"},
            {"Authorization": "Basic dXNlcjpwYXNz"},
            {"Authorization": "Bearer " + ("x" * 4096)},
        ]
        for hdrs in bad_headers_list:
            resp = isolated_client.get("/providers", headers=hdrs)
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code == 401

    @pytest.mark.parametrize(
        "path",
        [
            "/auth/login",
            "/auth/logout",
            "/oauth/start/not_a_real_service",
            "/oauth/start/..%2f..%2fetc",
            "/oauth/receive?state=bad&code=abc",
            "/oauth/receive?error=access_denied&error_description=<script>alert(1)</script>",
            "/oauth/receive/unknown_svc?token=abc",
            "/oauth/google/callback?state=invalid&code=xyz",
            "/oauth/bing/callback?state=invalid&code=xyz",
            "/oauth/invalid_family/callback?state=invalid&code=xyz",
            "/auth/google/callback?state=invalid&code=xyz",
        ],
    )
    def test_oauth_and_auth_routes_handle_malformed_inputs_without_500(
        self, isolated_client: TestClient, path: str
    ) -> None:
        resp = isolated_client.get(path, headers=_auth_headers(), follow_redirects=False)
        _assert_safe_response(resp)


class TestSearchSiloPostRawBodyFuzz:
    @pytest.mark.parametrize("endpoint", ALL_POST_ENDPOINTS)
    @pytest.mark.parametrize(
        ("case_name", "raw_body", "content_type"),
        MALFORMED_RAW_BODIES,
        ids=[c[0] for c in MALFORMED_RAW_BODIES],
    )
    def test_all_post_endpoints_reject_malformed_raw_bodies_with_4xx(
        self,
        isolated_client: TestClient,
        endpoint: str,
        case_name: str,
        raw_body: bytes,
        content_type: str,
    ) -> None:
        resp = isolated_client.post(
            endpoint,
            content=raw_body,
            headers=_auth_headers({"Content-Type": content_type}),
        )
        _assert_safe_response(resp, allow_502_503=False)
        assert resp.status_code in (400, 415, 422), (
            f"{endpoint} [{case_name}] returned unexpected HTTP {resp.status_code}: {resp.text[:250]}"
        )


class TestSearchSiloNonFiniteFloatFuzz:
    @pytest.mark.parametrize("bad_num", ["NaN", "Infinity", "-Infinity"])
    def test_numeric_and_dict_fields_reject_non_finite_floats(
        self, isolated_client: TestClient, bad_num: str
    ) -> None:
        cases: list[tuple[str, str]] = [
            ("/briefs", f'{{"own_domain": "example.com", "top_n": {bad_num}}}'),
            ("/research", f'{{"own_domain": "example.com", "keywords": ["seo"], "top_n": {bad_num}}}'),
            ("/import/gsc", f'{{"own_domain": "example.com", "site": "https://example.com", "days": {bad_num}}}'),
            ("/backlinks", f'{{"own_domain": "example.com", "top": {bad_num}}}'),
            ("/silo/budgets", f'{{"provider": "serper", "daily_cap": {bad_num}}}'),
            (
                "/silo/chat",
                f'{{"message": "hello", "silo_context": {{"score": {bad_num}, "nested": [{{"x": {bad_num}}}]}}}}',
            ),
        ]
        for endpoint, raw_json in cases:
            resp = isolated_client.post(
                endpoint,
                content=raw_json.encode("utf-8"),
                headers=_auth_headers({"Content-Type": "application/json"}),
            )
            _assert_safe_response(resp)
            if endpoint != "/silo/chat":
                assert resp.status_code == 422, (
                    f"{endpoint} with {bad_num} returned {resp.status_code}: {resp.text[:250]}"
                )
            else:
                assert resp.status_code in (400, 422), (
                    f"/silo/chat with non-finite silo_context ({bad_num}) returned {resp.status_code}: {resp.text[:250]}"
                )


class TestSearchSiloDomainUrlAndBoundaryFuzz:
    @pytest.mark.parametrize("bad_domain", MALFORMED_DOMAINS)
    def test_domain_scoped_get_endpoints_reject_malformed_domains_with_422(
        self, isolated_client: TestClient, bad_domain: str
    ) -> None:
        for endpoint, extra_params in (
            ("/report", {}),
            ("/report.html", {}),
            ("/trends", {}),
            ("/brief", {"keyword": "construction adjudication"}),
            ("/ai/report", {}),
            ("/geo/2027", {"keyword": "construction adjudication"}),
        ):
            params = {"own_domain": bad_domain, **extra_params}
            resp = isolated_client.get(endpoint, params=params, headers=_auth_headers())
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code == 422, (
                f"GET {endpoint} domain={bad_domain!r} returned {resp.status_code}: {resp.text[:200]}"
            )

    @pytest.mark.parametrize("bad_domain", MALFORMED_DOMAINS)
    def test_domain_scoped_post_endpoints_reject_malformed_domains_with_422(
        self, isolated_client: TestClient, bad_domain: str
    ) -> None:
        payloads: list[tuple[str, dict[str, Any]]] = [
            ("/briefs", {"own_domain": bad_domain, "top_n": 5}),
            ("/research", {"own_domain": bad_domain, "keywords": ["seo"]}),
            ("/volumes", {"own_domain": bad_domain, "keywords": ["seo"]}),
            ("/serp-features", {"own_domain": bad_domain, "keywords": ["seo"]}),
            ("/backlinks", {"own_domain": bad_domain, "top": 5}),
            ("/ai/citations", {"own_domain": bad_domain, "queries": ["what is seo"]}),
            ("/import/gsc", {"own_domain": bad_domain, "site": "https://example.com"}),
            ("/import/bing", {"own_domain": bad_domain, "site": "https://example.com"}),
            (
                "/silo/generate-page",
                {
                    "own_domain": bad_domain,
                    "keyword": "adjudication",
                    "slug": "/adjudication",
                    "title": "Adjudication Guide",
                },
            ),
        ]
        for endpoint, body in payloads:
            resp = isolated_client.post(endpoint, json=body, headers=_auth_headers())
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code == 422, (
                f"POST {endpoint} domain={bad_domain!r} returned {resp.status_code}: {resp.text[:200]}"
            )

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_url_and_site_get_endpoints_handle_malformed_urls_without_500(
        self, isolated_client: TestClient, bad_url: str
    ) -> None:
        for endpoint, param_key in (
            ("/audit", "url"),
            ("/ai/ready", "url"),
            ("/ai/access", "site"),
            ("/site-audit", "site"),
        ):
            resp = isolated_client.get(
                endpoint,
                params={param_key: bad_url},
                headers=_auth_headers(),
            )
            _assert_safe_response(resp)

    @pytest.mark.parametrize(
        "bad_path_domain",
        [
            "http://[::1",
            "evil..example.com",
            "-leading.com",
            "a" * 300,
            "bad%00domain.com",
        ],
    )
    def test_silo_site_path_endpoints_reject_malformed_domain_segments(
        self, isolated_client: TestClient, bad_path_domain: str
    ) -> None:
        for suffix in ("content-pack", "developments", "pages"):
            resp = isolated_client.get(
                f"/silo/site/{bad_path_domain}/{suffix}",
                headers=_auth_headers(),
            )
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code in (400, 404, 422)

    def test_valid_local_db_endpoints_and_boundary_inputs_succeed_offline(
        self, isolated_client: TestClient
    ) -> None:
        # Local DB-backed GET endpoints with clean domain must return 200 offline
        for endpoint, params in (
            ("/providers", {}),
            ("/silo/providers", {"own_domain": "acme.example.org"}),
            ("/report", {"own_domain": "acme.example.org", "top_n": 5}),
            ("/report.html", {"own_domain": "acme.example.org", "top_n": 5}),
            ("/trends", {"own_domain": "acme.example.org", "top_n": 5}),
            ("/brief", {"own_domain": "acme.example.org", "keyword": "cost management", "top_n": 5}),
            ("/ai/report", {"own_domain": "acme.example.org"}),
            ("/geo/2027", {"own_domain": "acme.example.org", "keyword": "cost management"}),
            ("/silo/site/acme.example.org/content-pack", {}),
            ("/silo/site/acme.example.org/developments", {}),
            ("/silo/site/acme.example.org/pages", {}),
        ):
            resp = isolated_client.get(endpoint, params=params, headers=_auth_headers())
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code == 200, f"GET {endpoint} failed ({resp.status_code}): {resp.text[:250]}"

        # Local POST endpoints that work purely against SQLite / temp disk
        r_briefs = isolated_client.post(
            "/briefs",
            json={"own_domain": "acme.example.org", "top_n": 5},
            headers=_auth_headers(),
        )
        _assert_safe_response(r_briefs, allow_502_503=False)
        assert r_briefs.status_code == 200

        r_budget = isolated_client.post(
            "/silo/budgets",
            json={"provider": "serper", "daily_cap": 100, "site_domain": "acme.example.org"},
            headers=_auth_headers(),
        )
        _assert_safe_response(r_budget, allow_502_503=False)
        assert r_budget.status_code == 200

        r_map = isolated_client.post(
            "/silo/map",
            json={
                "services": ["construction adjudication", "contract claims"],
                "own_domain": "acme.example.org",
                "brand_name": "Acme QS",
                "live_research": False,
            },
            headers=_auth_headers(),
        )
        _assert_safe_response(r_map, allow_502_503=False)
        assert r_map.status_code == 200

    def test_oversized_and_whitespace_edge_cases_rejected_cleanly(
        self, isolated_client: TestClient
    ) -> None:
        huge = "x" * 20000
        edge_cases: list[tuple[str, dict[str, Any]]] = [
            ("/research", {"own_domain": "acme.example.org", "keywords": ["   ", "\t\n"]}),
            ("/research", {"own_domain": "acme.example.org", "keywords": [huge]}),
            ("/research", {"own_domain": "acme.example.org", "keywords": ["seo"], "top_n": 0}),
            ("/research", {"own_domain": "acme.example.org", "keywords": ["seo"], "top_n": 999999}),
            ("/volumes", {"own_domain": "acme.example.org", "keywords": ["   "]}),
            ("/serp-features", {"own_domain": "acme.example.org", "keywords": ["   "]}),
            ("/ai/citations", {"own_domain": "acme.example.org", "queries": ["   "]}),
            ("/silo/budgets", {"provider": " ", "daily_cap": 10}),
            ("/silo/budgets", {"provider": "serper", "daily_cap": -1}),
            ("/silo/budgets", {"provider": "serper", "daily_cap": 10**9}),
            ("/silo/providers/oauth-client", {"family": "unknown", "client_id": "abc", "client_secret": "def"}),
            ("/silo/providers/oauth-client", {"family": "google", "client_id": "   ", "client_secret": "   "}),
            ("/silo/providers/oauth-popup", {"service": "not_a_service"}),
            ("/silo/providers/keys", {"keys": {"UNKNOWN_SECRET_KEY": "val", "SERPER_API_KEY": huge}}),
            ("/silo/map", {"services": [], "own_domain": "acme.example.org"}),
            ("/silo/map", {"services": ["   ", "\n\t"], "own_domain": "acme.example.org"}),
            ("/silo/map", {"services": [huge], "own_domain": "acme.example.org"}),
            (
                "/silo/generate-page",
                {
                    "own_domain": "acme.example.org",
                    "keyword": "   ",
                    "slug": "/test",
                    "title": "Test Page",
                },
            ),
            (
                "/silo/generate-page",
                {
                    "own_domain": "acme.example.org",
                    "keyword": "adjudication",
                    "slug": "   ",
                    "title": "Test Page",
                },
            ),
            (
                "/silo/generate-page",
                {
                    "own_domain": "acme.example.org",
                    "keyword": "adjudication",
                    "slug": "/test",
                    "title": "   ",
                },
            ),
            ("/silo/chat", {"message": ""}),
            ("/silo/chat", {"message": huge}),
        ]
        for endpoint, payload in edge_cases:
            resp = isolated_client.post(endpoint, json=payload, headers=_auth_headers())
            _assert_safe_response(resp, allow_502_503=False)
            if endpoint == "/silo/providers/keys":
                assert resp.status_code in (200, 400, 422)
            else:
                assert resp.status_code in (400, 422), (
                    f"POST {endpoint} payload={str(payload)[:120]} returned {resp.status_code}: {resp.text[:250]}"
                )

    def test_serp_and_query_param_boundary_fuzz(self, isolated_client: TestClient) -> None:
        cases = [
            ("/serp", {"q": "   "}),
            ("/serp", {"q": "seo", "engines": "a,b,c,d,e,f,g,h,i"}),
            ("/serp", {"q": "seo", "save": "true"}),
            ("/serp", {"q": "seo", "save": "true", "own_domain": "http://[::1"}),
            ("/report", {"own_domain": "acme.example.org", "top_n": "not-an-int"}),
            ("/report", {"own_domain": "acme.example.org", "top_n": -5}),
            ("/report", {"own_domain": "acme.example.org", "top_n": 9999}),
            ("/brief", {"own_domain": "acme.example.org", "keyword": "   "}),
            ("/geo/2027", {"own_domain": "acme.example.org", "keyword": "   "}),
            ("/site-audit", {"site": "https://example.com", "limit": 0}),
            ("/site-audit", {"site": "https://example.com", "limit": 99999}),
            ("/site-audit", {"site": "https://example.com", "save": "true"}),
        ]
        for endpoint, params in cases:
            resp = isolated_client.get(endpoint, params=params, headers=_auth_headers())
            _assert_safe_response(resp, allow_502_503=False)
            assert resp.status_code == 422, (
                f"GET {endpoint} params={params!r} returned {resp.status_code}: {resp.text[:200]}"
            )
