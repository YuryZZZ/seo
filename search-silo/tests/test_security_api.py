"""Security regression tests for Search Silo API (S1, S2, S3, S15)."""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import cloud_vault
from search_silo.store import Store


class FakeBytesResp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestSearchSiloApiSecurity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "sec_silo.db")
        self._env_keys = [
            "SEARCH_SILO_DB",
            "SEARCH_SILO_API_TOKEN",
            "SESSION_SECRET_KEY",
            "OAUTH_STATE_SIGNING_KEY",
            "ALLOWED_GOOGLE_EMAILS",
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "PUBLIC_BASE_URL",
            "TRUST_PROXY_HEADERS",
            "ALLOWED_PUBLIC_HOSTS",
            "K_SERVICE",
            "SEARCH_SILO_ENV",
        ]
        self.saved = {k: os.environ.get(k) for k in self._env_keys}
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = "sec-test-token"
        os.environ["SESSION_SECRET_KEY"] = "sec-session-secret"
        os.environ.pop("PUBLIC_BASE_URL", None)
        os.environ.pop("TRUST_PROXY_HEADERS", None)
        os.environ.pop("ALLOWED_PUBLIC_HOSTS", None)
        os.environ.pop("ALLOWED_GOOGLE_EMAILS", None)
        os.environ.pop("K_SERVICE", None)
        os.environ.pop("SEARCH_SILO_ENV", None)
        self.client = TestClient(api_module.app)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- S1: IAP header spoof

    def test_s1_forged_iap_header_rejected_when_token_unset(self):
        os.environ.pop("SEARCH_SILO_API_TOKEN", None)
        headers = {"X-Goog-Authenticated-User-Email": "accounts.google.com:admin@example.com"}
        r1 = self.client.get("/providers", headers=headers)
        r2 = self.client.get("/silo/providers", headers=headers)
        self.assertEqual(r1.status_code, 503)
        self.assertEqual(r2.status_code, 503)

    def test_s1_forged_iap_header_rejected_when_token_set(self):
        headers = {"X-Goog-Authenticated-User-Email": "accounts.google.com:admin@example.com"}
        r1 = self.client.get("/providers", headers=headers)
        r2 = self.client.get("/silo/providers", headers=headers)
        r3 = self.client.post("/silo/providers/keys", headers=headers, json={"keys": {"SERPER_API_KEY": "x"}})
        self.assertEqual(r1.status_code, 401)
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r3.status_code, 401)

        cfg = self.client.get("/ui/config", headers=headers)
        self.assertEqual(cfg.status_code, 200)
        self.assertFalse(cfg.json()["authenticated"])
        self.assertIsNone(cfg.json()["user_email"])

    def test_s1_valid_token_still_authenticates(self):
        r = self.client.get("/providers", headers={"X-Silo-Token": "sec-test-token"})
        self.assertEqual(r.status_code, 200)

    # ---------------------------------------------------------------- S2: Broker return & provider write auth

    def test_s2_unsigned_oauth_receive_rejected(self):
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.forged"}).encode()).decode()
        # No initiating silo_oauth_state cookie -> must be refused even with forged silo_oauth_svc
        r1 = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r1.status_code, 403)
        self.assertNotIn("silo_session", r1.cookies)

        self.client.cookies.set("silo_oauth_svc", "webui_admin", domain="testserver.local")
        r2 = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r2.status_code, 403)
        self.assertNotIn("silo_session", r2.cookies)

        self.client.cookies.set(api_module.OAUTH_STATE_COOKIE, "tampered.sig", domain="testserver.local")
        r3 = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r3.status_code, 403)
        self.assertNotIn("silo_session", r3.cookies)
        self.client.cookies.clear()

    def test_s2_unauthenticated_provider_token_overwrite_blocked(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-test.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "gsec"
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.attacker"}).encode()).decode()

        # Direct unauthenticated call to /oauth/receive/{service}
        for svc in ("google_search_console", "google_ads", "bing"):
            r = self.client.get(f"/oauth/receive/{svc}", params={"payload": tok})
            self.assertEqual(r.status_code, 403, f"{svc} must reject missing OAuth state")

        # Unauthenticated /oauth/start/{provider_service} must be rejected
        self.assertEqual(self.client.get("/oauth/start/google_search_console", follow_redirects=False).status_code, 401)
        self.assertEqual(self.client.get("/oauth/start/bing", follow_redirects=False).status_code, 401)

        # Start unauthenticated webui_admin login, then try to swap service to google_search_console
        r_start = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)
        r_swap = self.client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r_swap.status_code, 403)

        st = Store(self.db_path)
        try:
            self.assertEqual(cloud_vault.list_secret_names(st, "oauth_tokens"), [])
        finally:
            st.close()

    def test_s2_authenticated_admin_can_connect_provider_and_choose_any_email_works(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-test.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "gsec"
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.valid"}).encode()).decode()

        # 1. Choose Any Email login when ALLOWED_GOOGLE_EMAILS is empty
        r_start = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)
        self.assertIn("prompt=select_account", r_start.headers["location"])

        with patch(
            "urllib.request.urlopen",
            return_value=FakeBytesResp({"email": "any.verified.user@gmail.com", "name": "Any User"}),
        ):
            # Tampered state parameter must also be rejected
            bad_state = self.client.get("/oauth/receive", params={"payload": tok, "state": "forged.sig"})
            self.assertEqual(bad_state.status_code, 403)

            r_login = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r_login.status_code, 200, r_login.text)
        self.assertIn("silo_session", r_login.cookies)

        # 2. Authenticated admin (via X-Silo-Token) starts popup for google_search_console
        #    and completes via /oauth/receive without needing X-Silo-Token on browser GET redirect
        admin_client = TestClient(api_module.app)
        r_pop = admin_client.post(
            "/silo/providers/oauth-popup",
            headers={"X-Silo-Token": "sec-test-token"},
            json={"service": "google_search_console"},
        )
        self.assertEqual(r_pop.status_code, 200, r_pop.text)

        with patch("urllib.request.urlopen", return_value=FakeBytesResp({"scope": "webmasters.readonly"})):
            r_gsc = admin_client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r_gsc.status_code, 200, r_gsc.text)

        st = Store(self.db_path)
        try:
            self.assertIn("google_search_console", cloud_vault.list_secret_names(st, "oauth_tokens"))
        finally:
            st.close()

    # ---------------------------------------------------------------- S3: Reflected XSS & CSP

    def test_s3_popup_escapes_script_breakout_and_sets_csp(self):
        xss = "</script><script>alert(1)</script>"
        r = self.client.get("/oauth/google/callback", params={"error": xss})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("</script><script>alert(1)</script>", r.text)
        self.assertNotIn("<script>alert(1)</script>", r.text)
        self.assertNotIn("onclick=", r.text)
        csp = r.headers.get("content-security-policy", "")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'nonce-", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")

        # Direct _popup_html check for <, >, &, \u2028, \u2029
        resp = api_module._popup_html(
            "Title <script>",
            "Msg & <b>bold</b>",
            {"ok": False, "detail": "</script><script>x&y\u2028\u2029"},
            status_code=400,
        )
        body = resp.body.decode("utf-8")
        self.assertIn("\\u003c/script\\u003e\\u003cscript\\u003ex\\u0026y\\u2028\\u2029", body)
        self.assertNotIn("Msg & <b>bold</b>", body)
        self.assertIn("Msg &amp; &lt;b&gt;bold&lt;/b&gt;", body)

    # ---------------------------------------------------------------- S15: X-Forwarded-Host trust

    def test_s15_forwarded_host_requires_explicit_opt_in(self):
        evil_headers = {
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "evil-attacker.a.run.app",
        }
        # Default: TRUST_PROXY_HEADERS unset -> must ignore X-Forwarded-Host
        r1 = self.client.get("/ui/config", headers=evil_headers)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["callback_urls"]["google"], "http://testserver/oauth/google/callback")

        # Explicit TRUST_PROXY_HEADERS=1 with PUBLIC_BASE_URL unset -> trusts valid forwarded host
        os.environ["TRUST_PROXY_HEADERS"] = "1"
        r2 = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "studio.example.com"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["callback_urls"]["google"], "https://studio.example.com/oauth/google/callback")

        # Invalid / injection X-Forwarded-Host or X-Forwarded-Proto ignored even when TRUST_PROXY_HEADERS=1
        r3 = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Proto": "javascript", "X-Forwarded-Host": "evil.com/path"},
        )
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.json()["callback_urls"]["google"], "http://testserver/oauth/google/callback")

        # PUBLIC_BASE_URL always wins over X-Forwarded-Host even when TRUST_PROXY_HEADERS=1
        os.environ["PUBLIC_BASE_URL"] = "https://pinned.example.org/"
        r4 = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "studio.example.com"},
        )
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()["callback_urls"]["google"], "https://pinned.example.org/oauth/google/callback")


if __name__ == "__main__":
    unittest.main()
