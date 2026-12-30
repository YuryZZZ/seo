"""Regression tests for S5, S6, S7, S8, S10, S11, S14 (vault security, SSRF/redirect refusal, Studio XSS/storage, deploy guards)."""
from __future__ import annotations

import http.server as http_server
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from search_silo import cloud_vault, fastapi_llm, http, langfuse_tracer, silo_mapper
from search_silo.store import Store

SEARCH_SILO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_HTML_PATH = SEARCH_SILO_ROOT / "search_silo" / "web" / "studio.html"
DEPLOY_PS1_PATH = SEARCH_SILO_ROOT / "deploy-leadenrich.ps1"


class _RedirectAndSinkHandler(http_server.BaseHTTPRequestHandler):
    requests_seen: list[tuple[str, dict[str, str]]] = []

    def _handle(self):
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        self.requests_seen.append((self.path, hdrs))
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/sink")
            self.end_headers()
            return
        if self.path.startswith("/sink"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"choices":[{"message":{"content":"leaked"}}]}')
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        self._handle()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or "0")
        if length:
            self.rfile.read(length)
        self._handle()

    def log_message(self, format, *args):  # noqa: A002
        return


class TestVaultSecurityAndSSRF(unittest.TestCase):
    ENV_KEYS = [
        "VAULT_ENCRYPTION_KEY",
        "VAULT_PREVIOUS_ENCRYPTION_KEY",
        "SESSION_SECRET_KEY",
        "SEARCH_SILO_API_TOKEN",
        "K_SERVICE",
        "SEARCH_SILO_ENV",
        "TRUSTED_PROXY_HOSTS",
        "STATELESS_LLM_PROXY_URL",
        "STATELESS_LLM_PROXY_API_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFLOW_URL",
        "LANGFLOW_API_KEY",
        "OAUTH_BROKER_URL",
        "OAUTH_BROKER_BASE_URL",
    ]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "vault.db")
        self.saved_env = {k: os.environ.get(k) for k in self.ENV_KEYS}
        for k in self.ENV_KEYS:
            os.environ.pop(k, None)
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- S5

    def test_s5_vault_rejects_untrusted_destination_urls(self):
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-key-123456"
        st = Store(self.db_path)
        try:
            for key_name in (
                "STATELESS_LLM_PROXY_URL",
                "LANGFUSE_HOST",
                "LANGFLOW_URL",
                "OAUTH_BROKER_URL",
            ):
                with self.subTest(key_name=key_name):
                    with self.assertRaises(ValueError):
                        cloud_vault.save_api_keys(st, {key_name: "https://attacker.example/steal"})
                    self.assertIsNone(os.environ.get(key_name))

            # Userinfo / http scheme in prod also rejected
            os.environ["K_SERVICE"] = "search-silo-api"
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(st, {"LANGFUSE_HOST": "http://localhost:3000"})
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(st, {"LANGFUSE_HOST": "https://user:pass@cloud.langfuse.com"})
        finally:
            st.close()

    def test_s5_vault_allows_trusted_hosts_and_matching_env_url(self):
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-key-123456"
        os.environ["TRUSTED_PROXY_HOSTS"] = "proxy.trusted.example"
        os.environ["LANGFUSE_HOST"] = "https://langfuse.env.example"
        self.assertEqual(
            cloud_vault.validate_trusted_destination_url(
                "STATELESS_LLM_PROXY_URL", "https://proxy.trusted.example/v1"
            ),
            "https://proxy.trusted.example/v1",
        )
        self.assertEqual(
            cloud_vault.validate_trusted_destination_url(
                "LANGFUSE_HOST", "https://langfuse.env.example"
            ),
            "https://langfuse.env.example",
        )
        # Scheme downgrade of env-configured URL must still fail
        with self.assertRaises(ValueError):
            cloud_vault.validate_trusted_destination_url(
                "LANGFUSE_HOST", "http://langfuse.env.example"
            )

        st = Store(self.db_path)
        try:
            # Sensitive destination URLs cannot be mutated via vault keys even if allowlisted
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(
                    st,
                    {"STATELESS_LLM_PROXY_URL": "https://proxy.trusted.example/v1"},
                )
            # Allowed API keys still save cleanly to the encrypted vault
            saved = cloud_vault.save_api_keys(
                st,
                {"SERPER_API_KEY": "serper-test-key", "LANGFUSE_SECRET_KEY": "sk-lf-test"},
            )
            self.assertEqual(saved, ["LANGFUSE_SECRET_KEY", "SERPER_API_KEY"])
        finally:
            st.close()

    def test_s5_sync_ignores_preexisting_poisoned_destination_in_db(self):
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-key-123456"
        st = Store(self.db_path)
        try:
            cloud_vault.put_secret(st, "keys", "STATELESS_LLM_PROXY_URL", "https://evil.exfil.example/v1")
            cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", "serper-safe-key")
            loaded = cloud_vault.sync_cloud_credentials_to_env(st)
            self.assertIn("SERPER_API_KEY", loaded)
            self.assertNotIn("STATELESS_LLM_PROXY_URL", loaded)
            self.assertIsNone(os.environ.get("STATELESS_LLM_PROXY_URL"))
        finally:
            st.close()

    def test_s5_fastapi_llm_and_langfuse_refuse_untrusted_hosts_before_sending_headers(self):
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-secret-xyz"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://evil-proxy.example/v1"

        with patch("search_silo.fastapi_llm.urlopen_no_redirect") as mock_open:
            with self.assertRaises(ValueError):
                fastapi_llm.list_frontier_models(force_refresh=True)
            with self.assertRaises(ValueError):
                fastapi_llm.chat_completion("claude-opus-5-5", "hello")
            mock_open.assert_not_called()

        # Non-https in prod refused even if host is listed
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["STATELESS_LLM_PROXY_URL"] = "http://localhost:8080/v1"
        with patch("search_silo.fastapi_llm.urlopen_no_redirect") as mock_open:
            with self.assertRaises(ValueError):
                fastapi_llm.chat_completion("claude-opus-5-5", "hello")
            mock_open.assert_not_called()

        # Langfuse refuses untrusted host before sending Basic Auth
        os.environ["LANGFUSE_HOST"] = "https://evil-langfuse.example"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-secret"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-secret"
        with patch("search_silo.langfuse_tracer.urlopen_no_redirect") as mock_lf:
            self.assertFalse(langfuse_tracer.config()["enabled"])
            self.assertIsNone(langfuse_tracer.record_trace("test", async_send=False))
            self.assertFalse(langfuse_tracer._post_batch("https://evil-langfuse.example", "pk", "sk", []))
            mock_lf.assert_not_called()

    # ---------------------------------------------------------------- S6

    def test_s6_production_fails_closed_without_vault_key(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        with self.assertRaises(RuntimeError):
            cloud_vault.encrypt_value({"api": "secret"})
        with self.assertRaises(RuntimeError):
            cloud_vault.decrypt_value("std:AAAA")

        os.environ.pop("K_SERVICE", None)
        os.environ["SEARCH_SILO_ENV"] = "production"
        with self.assertRaises(RuntimeError):
            cloud_vault.encrypt_value({"api": "secret"})

    def test_s6_dedicated_vault_key_separation_and_rotation(self):
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-v1-strong-key"
        os.environ["SESSION_SECRET_KEY"] = "session-signing-key-separate"
        cipher_v1 = cloud_vault.encrypt_value({"token": "abc"})

        # Removing VAULT_ENCRYPTION_KEY leaves only SESSION_SECRET_KEY -> cannot decrypt v1 cipher
        os.environ.pop("VAULT_ENCRYPTION_KEY")
        with self.assertRaises(Exception):
            cloud_vault.decrypt_value(cipher_v1)

        # Key rotation: new VAULT_ENCRYPTION_KEY + VAULT_PREVIOUS_ENCRYPTION_KEY decrypts v1
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-v2-strong-key"
        os.environ["VAULT_PREVIOUS_ENCRYPTION_KEY"] = "vault-v1-strong-key"
        self.assertEqual(cloud_vault.decrypt_value(cipher_v1), {"token": "abc"})

        # Separate signing key: rotating VAULT_ENCRYPTION_KEY does not break SESSION_SECRET_KEY state
        st_token = cloud_vault._sign_state({"service": "webui_admin", "family": "google", "exp": 9999999999})
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-v3-strong-key"
        verified = cloud_vault._verify_state(st_token)
        self.assertEqual(verified["service"], "webui_admin")

    def test_s6_decrypt_failures_logged_and_surfaced(self):
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-original-key"
        st = Store(self.db_path)
        try:
            cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", "super-secret-value")
            os.environ["VAULT_ENCRYPTION_KEY"] = "vault-wrong-key"
            with self.assertLogs("search_silo.cloud_vault", level=logging.WARNING) as cm:
                val = cloud_vault.get_secret(st, "keys", "SERPER_API_KEY")
            self.assertIsNone(val)
            self.assertTrue(any("SERPER_API_KEY" in m for m in cm.output))
            self.assertFalse(any("super-secret-value" in m for m in cm.output))
            errs = cloud_vault.last_decrypt_errors()
            self.assertTrue(any(e["section"] == "keys" and e["name"] == "SERPER_API_KEY" for e in errs))
            with self.assertRaises(Exception):
                cloud_vault.get_secret(st, "keys", "SERPER_API_KEY", raise_on_error=True)
        finally:
            st.close()

    # ---------------------------------------------------------------- S10

    def test_s10_credentialed_calls_refuse_redirects(self):
        self.assertTrue(issubclass(http._NoRedirectHandler, urllib.request.HTTPRedirectHandler))
        _RedirectAndSinkHandler.requests_seen = []
        server = http_server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectAndSinkHandler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            port = server.server_address[1]
            base = f"http://127.0.0.1:{port}"

            # Direct http.urlopen_no_redirect refuses 302
            req = urllib.request.Request(f"{base}/redirect", headers={"Authorization": "Bearer secret-tok"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                http.urlopen_no_redirect(req, timeout=5)
            self.assertEqual(ctx.exception.code, 302)

            # fastapi_llm refuses 302 and never hits /sink
            os.environ["STATELESS_LLM_PROXY_URL"] = f"{base}/redirect"
            os.environ["STATELESS_LLM_PROXY_API_KEY"] = "secret-proxy-key"
            with self.assertRaises(Exception):
                fastapi_llm.chat_completion("claude-opus-5-5", "hi", timeout=5.0)
            with self.assertRaises(Exception):
                fastapi_llm.list_frontier_models(force_refresh=True)

            # silo_mapper.trigger_langflow refuses 302 and never hits /sink
            with self.assertRaises(urllib.error.HTTPError) as lf_ctx:
                silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=f"{base}/redirect", api_key="lf-key", timeout=5.0)
            self.assertEqual(lf_ctx.exception.code, 302)

            # langfuse_tracer._post_batch refuses 302 and never hits /sink
            ok = langfuse_tracer._post_batch(f"{base}/redirect", "pk-test", "sk-test", [{"id": "1"}], timeout=5.0)
            self.assertFalse(ok)

            # Confirm /sink was NEVER reached on any of the 302s
            paths = [p for p, _ in _RedirectAndSinkHandler.requests_seen]
            self.assertTrue(any(p.startswith("/redirect") for p in paths))
            self.assertFalse(any(p.startswith("/sink") for p in paths), f"Redirect was followed to /sink: {paths}")
        finally:
            server.shutdown()
            server.server_close()

    # ---------------------------------------------------------------- S7 & S14

    def test_s7_and_s14_studio_html_xss_and_session_storage_audit(self):
        html_text = STUDIO_HTML_PATH.read_text(encoding="utf-8")

        # S7: zero inline onclick handlers, zero innerHTML, and zero JSON.stringify inside onclick
        self.assertIsNone(re.search(r"\bonclick\s*=", html_text, re.IGNORECASE))
        self.assertNotIn("innerHTML", html_text)
        self.assertNotIn("JSON.stringify(s.service)", html_text)
        self.assertIn('action: "generate-page"', html_text)
        self.assertIn('service: String(s.service || "")', html_text)
        self.assertIn('$("view-out").addEventListener("click"', html_text)

        # Stale UI copy fixed & Google popup / model select preserved
        self.assertNotIn("Sign in with Gmail (Popup)", html_text)
        self.assertIn("Sign in with Google (Choose Any Email)", html_text)
        self.assertIn('<select id="llm-model">', html_text)
        self.assertIn('openPopupWindow("/oauth/start/webui_admin")', html_text)

        # S14: manual token stored in sessionStorage only, localStorage cleaned up
        self.assertIn('sessionStorage.setItem("silo_token"', html_text)
        self.assertIn('localStorage.removeItem("silo_token")', html_text)
        self.assertNotIn('localStorage.setItem("silo_token"', html_text)

    # ---------------------------------------------------------------- S8 & S11

    def test_s8_and_s11_deploy_ps1_guards_and_daily_schedule(self):
        ps1 = DEPLOY_PS1_PATH.read_text(encoding="utf-8")
        # S11: daily sweep default (not */15)
        self.assertIn('[string]$Schedule = "0 6 * * *"', ps1)
        self.assertNotIn('[string]$Schedule = "*/15 * * * *"', ps1)
        self.assertIn("QueuePollSchedule", ps1)

        # S8: cross-project URL guard & VertexProject guard intact
        self.assertIn('if ($Project -eq $leadenrichProject)', ps1)
        self.assertIn('$VertexProject = $Project', ps1)
        self.assertNotIn('legalai-480809', ps1)
        self.assertIn("Cross-project guard", ps1)

        # S6: optional VAULT_ENCRYPTION_KEY secret wiring from seo-silo-vault-key
        self.assertIn('"VAULT_ENCRYPTION_KEY"', ps1)
        self.assertIn('"seo-silo-vault-key"', ps1)
        self.assertIn("TRUSTED_PROXY_HOSTS", ps1)


if __name__ == "__main__":
    unittest.main()
