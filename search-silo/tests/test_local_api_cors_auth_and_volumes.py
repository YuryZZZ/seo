"""Offline regression tests for TASK-142 Search Silo local integration fixes:
1. Localhost-only CORS middleware (enabled in non-production or via explicit non-wildcard
   SEARCH_SILO_CORS_ORIGINS; never '*' with credentials).
2. Local HTTP OAuth cookie Secure attribute via _cookie_secure(request) in auth_google_callback.
3. POST /volumes keyword normalization via _clean_keywords and HTTP 422 on all-blank/empty lists.
4. Studio UI generatePageForNode preset domain fallback (PRESET_SITE.domain).
"""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import httpx  # noqa: F401 - required by fastapi.testclient.TestClient
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
except ImportError as exc:
    if (getattr(exc, "name", "") or "").split(".")[0] not in ("fastapi", "httpx", "starlette"):
        raise
    raise unittest.SkipTest(f"fastapi/httpx not installed: {exc}")

from search_silo import api as api_module
from search_silo import competitors, web_auth

ROOT = Path(__file__).resolve().parents[1]
STUDIO_HTML_PATH = ROOT / "search_silo" / "web" / "studio.html"

TOKEN = "test-local-hardening-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OWN = "acme.example.com"
ENV_KEYS = [
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "SEARCH_SILO_ENV",
    "SEARCH_SILO_CORS_ORIGINS",
    "SEARCH_SILO_DB",
    "SEARCH_SILO_API_TOKEN",
    "SESSION_SECRET_KEY",
    "TRUST_PROXY_HEADERS",
    "TRUST_FORWARDED_HOST",
]


class _EnvIsolatedTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "silo.db")
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SESSION_SECRET_KEY"] = "test-session-secret-key-123456"

    def tearDown(self) -> None:
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestLocalCors(_EnvIsolatedTestCase):
    def test_local_app_allows_waterfall_dashboard_and_localhost_origins_with_credentials(self) -> None:
        client = TestClient(api_module.app)
        for origin in (
            "http://127.0.0.1:8082",  # Local Waterfall Studio
            "http://127.0.0.1:8080",  # Local Root Dashboard
            "http://127.0.0.1:8090",  # Local Search Silo Studio
            "http://localhost",
            "http://localhost:3000",
            "http://[::1]:5173",
            "https://localhost:8443",
        ):
            r = client.get("/health", headers={"Origin": origin})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers.get("access-control-allow-origin"), origin, origin)
            self.assertNotEqual(r.headers.get("access-control-allow-origin"), "*")
            self.assertEqual(r.headers.get("access-control-allow-credentials"), "true", origin)

    def test_local_app_blocks_non_localhost_and_spoofed_origins(self) -> None:
        client = TestClient(api_module.app)
        for origin in (
            "https://evil.example",
            "https://evil.example.com",
            "http://localhost.evil.com",
            "http://127.0.0.1.evil.com:3000",
            "null",
        ):
            r = client.get("/health", headers={"Origin": origin})
            self.assertEqual(r.status_code, 200)
            self.assertIsNone(r.headers.get("access-control-allow-origin"), origin)

            pre = client.options(
                "/health",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            self.assertEqual(pre.status_code, 400, origin)
            self.assertIsNone(pre.headers.get("access-control-allow-origin"), origin)

    def test_local_preflight_allows_explicit_headers_and_rejects_unlisted(self) -> None:
        client = TestClient(api_module.app)
        for origin in ("http://127.0.0.1:8082", "http://127.0.0.1:8080"):
            ok = client.options(
                "/health",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Authorization, X-Silo-Token, Content-Type, Accept",
                },
            )
            self.assertEqual(ok.status_code, 200, f"{origin}: {ok.text}")
            self.assertEqual(ok.headers.get("access-control-allow-origin"), origin)
            self.assertEqual(ok.headers.get("access-control-allow-credentials"), "true")
            allowed_hdrs = {
                h.strip().lower()
                for h in (ok.headers.get("access-control-allow-headers") or "").split(",")
                if h.strip()
            }
            self.assertNotIn("*", allowed_hdrs)
            self.assertTrue(
                {"authorization", "x-silo-token", "content-type", "accept"}.issubset(allowed_hdrs),
                allowed_hdrs,
            )

        denied = client.options(
            "/health",
            headers={
                "Origin": "http://127.0.0.1:8082",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-Disallowed-Header",
            },
        )
        self.assertEqual(denied.status_code, 400, denied.text)

    def test_production_env_without_explicit_origins_disables_cors_middleware(self) -> None:
        for env_key, env_val in (
            ("K_SERVICE", "search-silo-prod"),
            ("CLOUD_RUN_JOB", "search-silo-job"),
            ("SEARCH_SILO_ENV", "production"),
        ):
            with self.subTest(env_key=env_key):
                for k in ("K_SERVICE", "CLOUD_RUN_JOB", "SEARCH_SILO_ENV", "SEARCH_SILO_CORS_ORIGINS"):
                    os.environ.pop(k, None)
                os.environ[env_key] = env_val
                fresh = FastAPI()

                @fresh.get("/health")
                def _health():
                    return {"status": "ok"}

                registered = api_module._configure_cors(fresh)
                self.assertFalse(registered)
                client = TestClient(fresh)
                r = client.get("/health", headers={"Origin": "http://127.0.0.1:8082"})
                self.assertEqual(r.status_code, 200)
                self.assertIsNone(r.headers.get("access-control-allow-origin"))

        # Wildcard-only SEARCH_SILO_CORS_ORIGINS in production must still stay disabled.
        os.environ["K_SERVICE"] = "search-silo-prod"
        os.environ["SEARCH_SILO_CORS_ORIGINS"] = "*, https://*.bad.example"
        fresh_wc = FastAPI()
        self.assertFalse(api_module._configure_cors(fresh_wc))

    def test_production_env_with_explicit_cors_origins_allows_only_explicit_not_localhost(self) -> None:
        os.environ["K_SERVICE"] = "search-silo-prod"
        os.environ["SEARCH_SILO_CORS_ORIGINS"] = "https://studio.example.com/, *"
        fresh = FastAPI()

        @fresh.get("/health")
        def _health():
            return {"status": "ok"}

        self.assertTrue(api_module._configure_cors(fresh))
        client = TestClient(fresh)

        ok = client.get("/health", headers={"Origin": "https://studio.example.com"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "https://studio.example.com")
        self.assertEqual(ok.headers.get("access-control-allow-credentials"), "true")

        for blocked_origin in ("http://127.0.0.1:8082", "http://localhost:3000", "https://evil.example"):
            r = client.get("/health", headers={"Origin": blocked_origin})
            self.assertEqual(r.status_code, 200)
            self.assertIsNone(r.headers.get("access-control-allow-origin"), blocked_origin)

    def test_explicit_cors_origins_env_adds_origins_and_excludes_wildcard(self) -> None:
        os.environ["SEARCH_SILO_CORS_ORIGINS"] = (
            "*, https://dev.local:3000/, http://studio.internal, http://*.bad.example, not-an-origin"
        )
        self.assertEqual(
            api_module._cors_explicit_origins(),
            ["https://dev.local:3000", "http://studio.internal"],
        )
        fresh = FastAPI()

        @fresh.get("/health")
        def _health():
            return {"status": "ok"}

        self.assertTrue(api_module._configure_cors(fresh))
        client = TestClient(fresh)

        for allowed in ("https://dev.local:3000", "http://studio.internal", "http://127.0.0.1:8082"):
            r = client.get("/health", headers={"Origin": allowed})
            self.assertEqual(r.headers.get("access-control-allow-origin"), allowed, allowed)
            self.assertEqual(r.headers.get("access-control-allow-credentials"), "true", allowed)

        blocked = client.get("/health", headers={"Origin": "https://evil.example"})
        self.assertIsNone(blocked.headers.get("access-control-allow-origin"))


class TestAuthGoogleCallbackCookieSecure(_EnvIsolatedTestCase):
    def _call_callback(self, base_url: str, headers: dict[str, str] | None = None):
        client = TestClient(api_module.app, base_url=base_url)
        with mock.patch.object(
            web_auth,
            "exchange_code",
            return_value={"email": "dev@example.com", "name": "Local Dev"},
        ):
            return client.get(
                "/auth/google/callback",
                params={"code": "fake-code", "state": "fake-state"},
                headers=headers or {},
                follow_redirects=False,
            )

    def test_local_http_callback_omits_secure_flag_on_127_0_0_1(self) -> None:
        resp = self._call_callback("http://127.0.0.1:8090")
        self.assertEqual(resp.status_code, 302)
        cookie_hdr = resp.headers.get("set-cookie", "")
        self.assertIn(f"{web_auth.COOKIE_NAME}=", cookie_hdr)
        self.assertIn("HttpOnly", cookie_hdr)
        self.assertIn("SameSite=lax", cookie_hdr)
        self.assertNotIn("; Secure", cookie_hdr)

    def test_untrusted_forwarded_proto_does_not_force_secure_cookie(self) -> None:
        resp = self._call_callback(
            "http://127.0.0.1:8090",
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("; Secure", resp.headers.get("set-cookie", ""))

    def test_trusted_forwarded_proto_https_sets_secure_cookie(self) -> None:
        os.environ["TRUST_PROXY_HEADERS"] = "1"
        resp = self._call_callback(
            "http://127.0.0.1:8090",
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("; Secure", resp.headers.get("set-cookie", ""))

    def test_https_callback_keeps_secure_flag(self) -> None:
        resp = self._call_callback("https://127.0.0.1:8090")
        self.assertEqual(resp.status_code, 302)
        cookie_hdr = resp.headers.get("set-cookie", "")
        self.assertIn(f"{web_auth.COOKIE_NAME}=", cookie_hdr)
        self.assertIn("; Secure", cookie_hdr)

    def test_production_env_keeps_secure_flag_even_over_http(self) -> None:
        for env_key, env_val in (
            ("K_SERVICE", "search-silo"),
            ("CLOUD_RUN_JOB", "search-silo-job"),
            ("SEARCH_SILO_ENV", "production"),
        ):
            with self.subTest(env_key=env_key):
                for k in ("K_SERVICE", "CLOUD_RUN_JOB", "SEARCH_SILO_ENV"):
                    os.environ.pop(k, None)
                os.environ[env_key] = env_val
                resp = self._call_callback("http://127.0.0.1:8090")
                self.assertEqual(resp.status_code, 302)
                self.assertIn("; Secure", resp.headers.get("set-cookie", ""))


class TestVolumesNormalization(_EnvIsolatedTestCase):
    def test_volumes_normalizes_and_deduplicates_keywords(self) -> None:
        client = TestClient(api_module.app)
        captured: list[tuple[object, str, str]] = []

        def fake_fetch_volumes(_store, _reg, kws, country, language):
            captured.append((kws, country, language))
            return {"status": "ok", "requested": len(kws or []), "returned": 0}

        with mock.patch.object(competitors, "fetch_volumes", side_effect=fake_fetch_volumes):
            r = client.post(
                "/volumes",
                headers=AUTH,
                json={
                    "own_domain": OWN,
                    "keywords": ["  Loft   Conversion ", "loft conversion", "  ", "\tRoof\nExtension"],
                    "country": " GB ",
                    "language": " EN ",
                },
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(captured, [(["loft conversion", "roof extension"], "gb", "en")])

    def test_volumes_rejects_all_blank_or_empty_keywords_with_422(self) -> None:
        client = TestClient(api_module.app)
        for bad_keywords in (["   ", "\t\n", ""], []):
            with self.subTest(bad_keywords=bad_keywords):
                with mock.patch.object(competitors, "fetch_volumes") as m_fetch:
                    r = client.post(
                        "/volumes",
                        headers=AUTH,
                        json={"own_domain": OWN, "keywords": bad_keywords},
                    )
                self.assertEqual(r.status_code, 422, r.text)
                m_fetch.assert_not_called()

    def test_volumes_omitted_or_null_keywords_passes_none(self) -> None:
        client = TestClient(api_module.app)
        captured: list[object] = []

        def fake_fetch_volumes(_store, _reg, kws, _country, _language):
            captured.append(kws)
            return {"status": "skipped", "detail": "no keywords"}

        with mock.patch.object(competitors, "fetch_volumes", side_effect=fake_fetch_volumes):
            r1 = client.post("/volumes", headers=AUTH, json={"own_domain": OWN})
            r2 = client.post("/volumes", headers=AUTH, json={"own_domain": OWN, "keywords": None})
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(captured, [None, None])


class TestStudioPresetDomainFallback(unittest.TestCase):
    def test_generate_page_for_node_uses_preset_site_domain(self) -> None:
        html_text = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        script = re.findall(r"<script>(.*?)</script>", html_text, flags=re.DOTALL)[0]
        match = re.search(
            r"window\.generatePageForNode\s*=\s*async function\([^)]*\)\s*\{(.*?)\n\};",
            script,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "generatePageForNode not found in studio.html")
        assert match is not None
        body = match.group(1)
        self.assertIn("PRESET_SITE.domain", body)
        self.assertNotIn("costs-and-contracts.co.uk", body)
        self.assertIn(f'domain: "{api_module.COSTS_CONTRACTS_DOMAIN}"', script)


if __name__ == "__main__":
    unittest.main()
