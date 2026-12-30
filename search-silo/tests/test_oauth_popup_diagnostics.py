import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from search_silo import api as api_module

ENV_KEYS = [
    "SEARCH_SILO_DB",
    "SEARCH_SILO_API_TOKEN",
    "SESSION_SECRET_KEY",
    "ALLOWED_GOOGLE_EMAILS",
    "BING_WEBMASTER_API_KEY",
    "BING_CLIENT_ID",
    "MS_CLIENT_ID",
    "BING_CLIENT_SECRET",
    "MS_CLIENT_SECRET",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "OAUTH_BROKER_BASE_URL",
    "OAUTH_BROKER_URL",
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "SEARCH_SILO_ENV",
    "VAULT_ENCRYPTION_KEY",
    "SEARCH_SILO_STRICT_VAULT",
]


class TestOAuthPopupDiagnostics(unittest.TestCase):
    def setUp(self):
        self._saved_env = {k: os.environ.get(k) for k in ENV_KEYS}
        for k in ENV_KEYS:
            os.environ.pop(k, None)
        self.tmpdir = tempfile.mkdtemp(prefix="silo_oauth_diag_")
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmpdir, "test.db")
        os.environ["SEARCH_SILO_API_TOKEN"] = "enterprise-test-token"
        os.environ["SESSION_SECRET_KEY"] = "test-session-secret-key-1234567890"
        self.client = TestClient(api_module.app)
        self.headers = {"X-Silo-Token": "enterprise-test-token"}

    def tearDown(self):
        # Restore any keys we touched and clean up the temp DB.
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_oauth_popup_returns_sanitized_422_when_client_missing(self):
        resp = self.client.post(
            "/silo/providers/oauth-popup",
            json={"service": "bing"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 422, resp.text)
        detail = resp.json().get("detail", "")
        self.assertIn("OAuth client", detail)
        self.assertIn("not configured", detail.lower())
        self.assertEqual(
            self.client.post(
                "/silo/providers/oauth-popup",
                json={"service": "not_a_service"},
                headers=self.headers,
            ).status_code,
            422,
        )
        g_resp = self.client.post(
            "/silo/providers/oauth-popup",
            json={"service": "google_search_console"},
            headers=self.headers,
        )
        self.assertEqual(g_resp.status_code, 422, g_resp.text)
        self.assertIn("OAuth client", g_resp.json().get("detail", ""))

    def test_providers_hints_when_clients_and_keys_absent(self):
        resp = self.client.get("/silo/providers", headers=self.headers)
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        services = data["oauth_services"]
        for svc in ("webui_admin", "google_search_console", "google_ads", "bing"):
            self.assertIn(svc, services)
            self.assertFalse(services[svc]["connected"])
            self.assertTrue(services[svc]["hint"], f"{svc} should include a diagnostic hint")
        self.assertIn("OAuth client", services["bing"]["hint"])
        self.assertIn("BING_WEBMASTER_API_KEY", services["bing"]["hint"])
        self.assertIn("GOOGLE_CLIENT_ID", services["google_search_console"]["hint"])
        self.assertIn("OAuth client", services["google_ads"]["hint"])

    def test_bing_api_key_marks_connected_and_clears_hint_without_leaking_secret(self):
        secret = "test-bing-key-value-xyz987"
        os.environ["BING_WEBMASTER_API_KEY"] = secret
        resp = self.client.get("/silo/providers", headers=self.headers)
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        bing = data["oauth_services"]["bing"]
        self.assertTrue(bing["connected"])
        self.assertEqual(bing["auth_mode"], "api_key")
        self.assertEqual(bing["hint"], "")
        self.assertNotIn(secret, json.dumps(data))

    def test_bing_client_configured_gives_actionable_hint_and_popup_url(self):
        client_id = "bing-test-client-id-123"
        client_secret = "bing-test-secret-value-456"
        os.environ["BING_CLIENT_ID"] = client_id
        os.environ["BING_CLIENT_SECRET"] = client_secret
        resp = self.client.get("/silo/providers", headers=self.headers)
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertTrue(data["oauth_clients"]["bing"]["configured"])
        self.assertEqual(data["oauth_clients"]["bing"]["source"], "env")
        bing = data["oauth_services"]["bing"]
        self.assertFalse(bing["connected"])
        self.assertIn("Authenticate via Popup", bing["hint"])
        self.assertIn("BING_WEBMASTER_API_KEY", bing["hint"])
        self.assertNotIn(client_id, json.dumps(bing))
        self.assertNotIn(client_secret, json.dumps(data))

        popup = self.client.post(
            "/silo/providers/oauth-popup",
            json={"service": "bing"},
            headers=self.headers,
        )
        self.assertEqual(popup.status_code, 200, popup.text)
        payload = popup.json()
        self.assertTrue(payload["url"].startswith("https://www.bing.com/webmasters/oauth/authorize"))
        self.assertIn("client_id=bing-test-client-id-123", payload["url"])
        self.assertTrue(payload["callback_url"].endswith("/oauth/bing/callback"))
        self.assertNotIn(client_secret, json.dumps(payload))

    def test_google_ads_hint_when_google_client_present_but_ads_env_missing(self):
        os.environ["GOOGLE_CLIENT_ID"] = "google-test-client-id"
        os.environ["GOOGLE_CLIENT_SECRET"] = "google-test-secret-value"
        os.environ["OAUTH_BROKER_BASE_URL"] = ""
        resp = self.client.get("/silo/providers", headers=self.headers)
        self.assertEqual(resp.status_code, 200, resp.text)
        gads = resp.json()["oauth_services"]["google_ads"]
        self.assertFalse(gads["connected"])
        self.assertIn("GOOGLE_ADS_DEVELOPER_TOKEN", gads["hint"])
        self.assertIn("GOOGLE_ADS_CUSTOMER_ID", gads["hint"])

        gsc = resp.json()["oauth_services"]["google_search_console"]
        self.assertFalse(gsc["connected"])
        self.assertIn("Authenticate via Popup", gsc["hint"])

        popup = self.client.post(
            "/silo/providers/oauth-popup",
            json={"service": "google_search_console"},
            headers=self.headers,
        )
        self.assertEqual(popup.status_code, 200, popup.text)
        payload = popup.json()
        self.assertIn("accounts.google.com", payload["url"])
        self.assertIn("client_id=google-test-client-id", payload["url"])
        self.assertNotIn("google-test-secret-value", json.dumps(payload))

    def test_studio_ui_renders_escaped_oauth_hint_without_inline_handlers(self):
        studio = Path(api_module.__file__).resolve().parent / "web" / "studio.html"
        html = studio.read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", html)
        self.assertIn('role: "oauth-hint"', html)
        self.assertIn("hintText", html)
        self.assertIn('action: "start-service-popup"', html)


if __name__ == "__main__":
    unittest.main()
