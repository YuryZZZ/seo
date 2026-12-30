"""Security regression tests for Search Silo (S1, S2, S3, S7, S14, S15)."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
import unittest
import urllib.parse
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import cloud_vault
from search_silo.store import Store


class _FakeBytesResp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestSecurityAuthAndXss(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "sec_silo.db")
        self.env_keys = [
            "SEARCH_SILO_DB",
            "SEARCH_SILO_API_TOKEN",
            "SESSION_SECRET_KEY",
            "OAUTH_STATE_SIGNING_KEY",
            "ALLOWED_GOOGLE_EMAILS",
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "PUBLIC_BASE_URL",
            "ALLOWED_PUBLIC_HOSTS",
            "ALLOWED_HOSTS",
            "TRUST_FORWARDED_HOST",
            "TRUST_PROXY_HEADERS",
            "IAP_AUDIENCE",
        ]
        self.saved = {k: os.environ.get(k) for k in self.env_keys}
        for k in self.env_keys:
            os.environ.pop(k, None)
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = "sec-test-api-token"
        os.environ["SESSION_SECRET_KEY"] = "sec-test-session-secret"
        self.client = TestClient(api_module.app)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- S1
    def test_s1_spoofed_iap_header_rejected(self):
        spoof = {"X-Goog-Authenticated-User-Email": "accounts.google.com:admin@example.com"}

        # With API token configured -> must return 401
        self.assertEqual(self.client.get("/providers", headers=spoof).status_code, 401)
        self.assertEqual(self.client.get("/silo/providers", headers=spoof).status_code, 401)
        self.assertEqual(
            self.client.post(
                "/silo/map",
                headers=spoof,
                json={"services": ["Roofing"], "own_domain": "example.com"},
            ).status_code,
            401,
        )

        # Without API token configured -> must fail closed with 503
        os.environ.pop("SEARCH_SILO_API_TOKEN", None)
        self.assertEqual(self.client.get("/providers", headers=spoof).status_code, 503)
        self.assertEqual(self.client.get("/silo/providers", headers=spoof).status_code, 503)

    # ---------------------------------------------------------------- S2
    def test_s2_forged_oauth_receive_rejected(self):
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.forged"}).encode()).decode()

        # No signed browser state cookie -> 403
        r1 = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r1.status_code, 403)
        self.assertNotIn("silo_session", r1.cookies)

        # Even with unsigned silo_oauth_svc cookie -> 403
        self.client.cookies.set("silo_oauth_svc", "webui_admin", domain="testserver.local")
        r2 = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r2.status_code, 403)
        self.assertNotIn("silo_session", r2.cookies)

        # Tampered silo_oauth_state cookie -> 403
        self.client.cookies.set(api_module.OAUTH_STATE_COOKIE, "tampered.badsignature", domain="testserver.local")
        r3 = self.client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r3.status_code, 403)
        self.client.cookies.clear()

        # Valid webui_admin state cookie cannot be replayed against /oauth/receive/google_search_console
        os.environ["GOOGLE_CLIENT_ID"] = "123-test.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "test-secret"
        start_resp = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(start_resp.status_code, 302)
        replay = self.client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(replay.status_code, 403)

        # Invalid state query param on /oauth/receive -> 403
        bad_param = self.client.get("/oauth/receive", params={"payload": tok, "state": "forged.state"})
        self.assertEqual(bad_param.status_code, 403)
        self.assertNotIn("silo_session", bad_param.cookies)

    def test_s2_provider_token_routes_require_admin_auth(self):
        # Configure Cloud SQL OAuth client so popup uses direct /oauth/google/callback state
        r_cl = self.client.post(
            "/silo/providers/oauth-client",
            headers={"X-Silo-Token": "sec-test-api-token"},
            json={"family": "google", "client_id": "123-cloud.apps.googleusercontent.com", "client_secret": "cloud-secret"},
        )
        self.assertEqual(r_cl.status_code, 200)

        # Unauthenticated /oauth/start/google_search_console -> 401
        r_unauth = self.client.get("/oauth/start/google_search_console", follow_redirects=False)
        self.assertEqual(r_unauth.status_code, 401)

        # Obtain a valid signed state via authenticated /silo/providers/oauth-popup
        r_pop = self.client.post(
            "/silo/providers/oauth-popup",
            headers={"X-Silo-Token": "sec-test-api-token"},
            json={"service": "google_search_console"},
        )
        self.assertEqual(r_pop.status_code, 200)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(r_pop.json()["url"]).query)
        signed_state = q["state"][0]

        # Unauthenticated browser cookie trying to write google_search_console via callback -> 401, no write
        forged_cookie = api_module._sign_oauth_browser_state("google_search_console", "google", authed=False, admin_actor="")
        unauth_client = TestClient(api_module.app)
        unauth_client.cookies.set(api_module.OAUTH_STATE_COOKIE, forged_cookie)
        r_cb_unauth = unauth_client.get("/oauth/google/callback", params={"code": "c1", "state": signed_state})
        self.assertEqual(r_cb_unauth.status_code, 401)
        st = Store(self.db_path)
        try:
            self.assertEqual(cloud_vault.list_secret_names(st, "oauth_tokens"), [])
        finally:
            st.close()

        # Authenticated admin with silo_session cookie -> succeeds on callback and stores provider token
        admin_client = TestClient(api_module.app)
        admin_cookie = api_module.web_auth.make_session_cookie("owner@example.com", "Owner")
        admin_client.cookies.set(api_module.web_auth.COOKIE_NAME, admin_cookie)
        r_start_admin = admin_client.get("/oauth/start/google_search_console", follow_redirects=False)
        self.assertEqual(r_start_admin.status_code, 302)

        # If admin logs out (silo_session removed) before /oauth/receive returns, it must reject 401
        admin_client.cookies.delete(api_module.web_auth.COOKIE_NAME)
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.gsc"}).encode()).decode()
        r_logged_out = admin_client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r_logged_out.status_code, 401)

        # Restore silo_session cookie -> succeeds and stores google_search_console token
        admin_client.cookies.set(api_module.web_auth.COOKIE_NAME, admin_cookie)
        with patch("urllib.request.urlopen", return_value=_FakeBytesResp({"scope": "webmasters.readonly"})):
            r_ok = admin_client.get("/oauth/receive/google_search_console", params={"payload": tok})
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        st = Store(self.db_path)
        try:
            self.assertIn("google_search_console", cloud_vault.list_secret_names(st, "oauth_tokens"))
        finally:
            st.close()

    def test_s2_webui_admin_empty_allowlist_allows_any_verified_email_and_enforces_nonempty(self):
        os.environ["GOOGLE_CLIENT_ID"] = "123-test.apps.googleusercontent.com"
        os.environ["GOOGLE_CLIENT_SECRET"] = "test-secret"
        tok = base64.urlsafe_b64encode(json.dumps({"access_token": "ya29.anyuser"}).encode()).decode()

        def fake_userinfo(_req, timeout=15):
            return _FakeBytesResp({"email": "any.verified@gmail.com", "name": "Any User", "email_verified": True})

        r_start = self.client.get("/oauth/start/webui_admin", follow_redirects=False)
        self.assertEqual(r_start.status_code, 302)

        # 1. Empty ALLOWED_GOOGLE_EMAILS -> any verified Google email allowed
        os.environ.pop("ALLOWED_GOOGLE_EMAILS", None)
        with patch("urllib.request.urlopen", side_effect=fake_userinfo):
            r_open = self.client.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r_open.status_code, 200, r_open.text)
        self.assertIn("silo_session", r_open.cookies)

        # 2. Non-empty ALLOWED_GOOGLE_EMAILS -> strictly enforced
        os.environ["ALLOWED_GOOGLE_EMAILS"] = "admin@example.com"
        c2 = TestClient(api_module.app)
        self.assertEqual(c2.get("/oauth/start/webui_admin", follow_redirects=False).status_code, 302)
        with patch("urllib.request.urlopen", side_effect=fake_userinfo):
            r_denied = c2.get("/oauth/receive", params={"payload": tok})
        self.assertEqual(r_denied.status_code, 403)
        self.assertNotIn("silo_session", r_denied.cookies)

    # ---------------------------------------------------------------- S3
    def test_s3_popup_html_escapes_script_breakout_and_sets_strict_csp(self):
        xss = "</script><script>alert(1)</script>"
        r = self.client.get("/oauth/google/callback", params={"error": xss})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("</script><script>", r.text)
        self.assertNotIn("<script>alert(1)</script>", r.text)
        csp = r.headers.get("content-security-policy", "")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'nonce-", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")

        # Direct _popup_html check for <, >, &, U+2028, U+2029 escaping in embedded JSON
        resp = api_module._popup_html(
            "Title <script>",
            "Body",
            {"type": "silo-oauth-done", "ok": False, "error": "x&y</script>\u2028\u2029" + ("a" * 300)},
            status_code=400,
        )
        html_body = resp.body.decode("utf-8")
        self.assertNotIn("x&y</script>", html_body)
        self.assertNotIn("\u2028", html_body)
        self.assertNotIn("\u2029", html_body)
        self.assertIn("\\u0026", html_body)

    # ---------------------------------------------------------------- S7 & S14
    def test_s7_s14_studio_html_has_no_unsafe_inline_onclick_or_localstorage_token(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        studio = r.text
        self.assertIsNone(re.search(r"\bonclick\s*=", studio, re.IGNORECASE))
        self.assertNotIn("innerHTML", studio)
        self.assertNotIn("onclick='generatePageForNode", studio)
        self.assertNotIn('onclick="startServicePopup', studio)
        self.assertIn('action: "generate-page"', studio)
        self.assertIn('action === "generate-page"', studio)
        self.assertIn('addEventListener("click"', studio)
        self.assertNotIn("Sign in with Gmail (Popup)", studio)
        self.assertIn("Sign in with Google (Choose Any Email)", studio)
        self.assertNotIn('localStorage.setItem("silo_token"', studio)
        self.assertIn('sessionStorage.setItem("silo_token"', studio)

    # ---------------------------------------------------------------- S15
    def test_s15_public_base_url_rejects_untrusted_forwarded_host(self):
        # Untrusted X-Forwarded-Host ignored when PUBLIC_BASE_URL and TRUST_FORWARDED_HOST are unset
        for host in ("evil.attacker.com", "evil-attacker.a.run.app", "localhost:8090"):
            r = self.client.get(
                "/ui/config",
                headers={"X-Forwarded-Host": host, "X-Forwarded-Proto": "https"},
            )
            self.assertEqual(r.status_code, 200)
            cb_google = r.json()["callback_urls"]["google"]
            self.assertNotIn(host, cb_google)
            self.assertEqual(cb_google, "http://testserver/oauth/google/callback")

        # When TRUST_FORWARDED_HOST=1 is explicitly set, valid X-Forwarded-Host is honoured
        os.environ["TRUST_FORWARDED_HOST"] = "1"
        r_local = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Host": "localhost:8090", "X-Forwarded-Proto": "http"},
        )
        self.assertEqual(r_local.json()["callback_urls"]["google"], "http://localhost:8090/oauth/google/callback")

        # Explicit allowlist honoured when TRUST_FORWARDED_HOST=1, other hosts still rejected
        os.environ["ALLOWED_PUBLIC_HOSTS"] = "studio.example.com"
        r_ok = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Host": "studio.example.com", "X-Forwarded-Proto": "https"},
        )
        self.assertEqual(r_ok.json()["callback_urls"]["google"], "https://studio.example.com/oauth/google/callback")
        r_bad = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Host": "evil.example.com", "X-Forwarded-Proto": "https"},
        )
        self.assertNotIn("evil.example.com", r_bad.json()["callback_urls"]["google"])
        self.assertEqual(r_bad.json()["callback_urls"]["google"], "http://testserver/oauth/google/callback")

        # PUBLIC_BASE_URL takes precedence even when TRUST_FORWARDED_HOST=1
        os.environ["PUBLIC_BASE_URL"] = "https://canonical.example.com/"
        r_pub = self.client.get(
            "/ui/config",
            headers={"X-Forwarded-Host": "studio.example.com", "X-Forwarded-Proto": "http"},
        )
        self.assertEqual(r_pub.json()["callback_urls"]["google"], "https://canonical.example.com/oauth/google/callback")


if __name__ == "__main__":
    unittest.main()
