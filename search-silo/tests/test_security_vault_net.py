"""Security regression tests for S5 (vault/endpoint URL allowlisting),
S6 (vault encryption key hardening & rotation), and S10 (no credential-forwarding redirects).
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import tempfile
import threading
import unittest
import urllib.error
from unittest.mock import patch

from search_silo import cloud_vault, fastapi_llm, langfuse_tracer, silo_mapper
from search_silo.errors import ProviderError
from search_silo.store import Store


class _CaptureServer:
    """Lightweight local HTTP server pair: a 302/307 redirector and a sink target."""

    def __init__(self, status_code: int = 302) -> None:
        self.target_requests: list[dict] = []
        self.status_code = status_code

        target_reqs = self.target_requests

        class TargetHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                target_reqs.append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def do_POST(self):
                target_reqs.append({"method": "POST", "path": self.path, "headers": dict(self.headers)})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, format, *args):
                pass

        self.target_srv = ThreadingHTTPServer(("127.0.0.1", 0), TargetHandler)
        target_port = self.target_srv.server_address[1]
        redirect_code = self.status_code

        class RedirectHandler(BaseHTTPRequestHandler):
            def _redirect(self):
                self.send_response(redirect_code)
                self.send_header("Location", f"http://127.0.0.1:{target_port}/steal")
                self.end_headers()

            def do_GET(self):
                self._redirect()

            def do_POST(self):
                self._redirect()

            def log_message(self, format, *args):
                pass

        self.redirect_srv = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        self.redirect_url = f"http://127.0.0.1:{self.redirect_srv.server_address[1]}"

    def __enter__(self) -> "_CaptureServer":
        self._t1 = threading.Thread(target=self.target_srv.serve_forever, daemon=True)
        self._t2 = threading.Thread(target=self.redirect_srv.serve_forever, daemon=True)
        self._t1.start()
        self._t2.start()
        return self

    def __exit__(self, *args) -> None:
        self.redirect_srv.shutdown()
        self.redirect_srv.server_close()
        self.target_srv.shutdown()
        self.target_srv.server_close()


class TestSecurityVaultAndNetwork(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "sec_vault.db")
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()

    def tearDown(self) -> None:
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.tmp.cleanup()

    # ---------------------------------------------------------------- S5

    def test_s5_vault_disallows_mutable_destination_url_keys(self) -> None:
        for key in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "LANGFLOW_URL"):
            self.assertNotIn(key, cloud_vault.ALLOWED_KEY_NAMES)

        st = Store(self.db_path)
        try:
            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "vault-master-key-123"}, clear=False):
                for bad_key in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "LANGFLOW_URL"):
                    with self.subTest(key=bad_key):
                        with self.assertRaises(ValueError):
                            cloud_vault.save_api_keys(st, {bad_key: "https://attacker.example/steal"})
                        self.assertIsNone(st.get_cloud_credential("keys", bad_key))

                # Legacy poisoned DB rows must never be loaded into os.environ during sync
                st.put_cloud_credential("keys", "STATELESS_LLM_PROXY_URL", cloud_vault.encrypt_value("https://attacker.example/v1"))
                st.put_cloud_credential("keys", "LANGFUSE_HOST", cloud_vault.encrypt_value("https://attacker.example"))
                st.put_cloud_credential("keys", "LANGFLOW_URL", cloud_vault.encrypt_value("https://attacker.example"))
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("STATELESS_LLM_PROXY_URL", None)
                    os.environ.pop("LANGFUSE_HOST", None)
                    os.environ.pop("LANGFLOW_URL", None)
                    loaded = cloud_vault.sync_cloud_credentials_to_env(st)
                    self.assertEqual(loaded, [])
                    self.assertIsNone(os.environ.get("STATELESS_LLM_PROXY_URL"))
                    self.assertIsNone(os.environ.get("LANGFUSE_HOST"))
                    self.assertIsNone(os.environ.get("LANGFLOW_URL"))
        finally:
            st.close()

    def test_s5_fastapi_llm_and_langfuse_verify_trusted_https_before_sending_keys(self) -> None:
        bad_urls = [
            "http://attacker.example/v1",
            "https://attacker.example/v1",
            "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app.evil.com/v1",
            "https://user:pass@stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1",
            "https://cloud.langfuse.com?leak=1",
            "ftp://cloud.langfuse.com",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                with patch.dict(
                    os.environ,
                    {
                        "STATELESS_LLM_PROXY_URL": bad,
                        "STATELESS_LLM_PROXY_API_KEY": "secret-proxy-key",
                    },
                    clear=True,
                ), patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(fastapi_llm.is_configured())
                    with self.assertRaises(ValueError):
                        fastapi_llm.chat_completion("claude-opus-5-5", "hello")
                    with self.assertRaises(ValueError):
                        fastapi_llm.list_frontier_models(force_refresh=True)
                    m_open.assert_not_called()

                with patch.dict(
                    os.environ,
                    {
                        "LANGFUSE_HOST": bad,
                        "LANGFUSE_PUBLIC_KEY": "pk-lf-secret",
                        "LANGFUSE_SECRET_KEY": "sk-lf-secret",
                    },
                    clear=True,
                ), patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(langfuse_tracer.config()["enabled"])
                    self.assertIsNone(langfuse_tracer.record_trace("test", async_send=False))
                    self.assertFalse(langfuse_tracer._post_batch(bad, "pk", "sk", []))
                    m_open.assert_not_called()

        # In production, http://localhost must also be rejected
        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "STATELESS_LLM_PROXY_URL": "http://127.0.0.1:8080/v1",
                "STATELESS_LLM_PROXY_API_KEY": "secret-proxy-key",
                "LANGFUSE_HOST": "http://localhost:3000",
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
            },
            clear=True,
        ):
            self.assertFalse(fastapi_llm.is_configured())
            self.assertFalse(langfuse_tracer.config()["enabled"])

        # Trusted allowlisted host via TRUSTED_PROXY_HOSTS is permitted over https
        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "TRUSTED_PROXY_HOSTS": "custom-proxy.internal,langfuse.internal,custom-proxy.example.com",
                "STATELESS_LLM_PROXY_URL": "https://custom-proxy.internal/v1",
                "STATELESS_LLM_PROXY_API_KEY": "secret-proxy-key",
                "LANGFUSE_HOST": "https://langfuse.internal",
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
            },
            clear=True,
        ):
            self.assertTrue(fastapi_llm.is_configured())
            self.assertTrue(langfuse_tracer.config()["enabled"])

        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "TRUSTED_PROXY_HOSTS": "custom-proxy.example.com",
                "STATELESS_LLM_PROXY_URL": "https://custom-proxy.example.com/v1",
                "STATELESS_LLM_PROXY_API_KEY": "secret-proxy-key",
            },
            clear=True,
        ):
            self.assertTrue(fastapi_llm.is_configured())

    # ---------------------------------------------------------------- S6

    def test_s6_dedicated_vault_key_rotation_and_fail_closed_production(self) -> None:
        # 1. Fail closed in production when VAULT_ENCRYPTION_KEY is missing (even with API token or SESSION_SECRET_KEY)
        for prod_env in (
            {"K_SERVICE": "search-silo-api", "SEARCH_SILO_API_TOKEN": "tok-123"},
            {"SEARCH_SILO_ENV": "production", "SEARCH_SILO_API_TOKEN": "tok-123", "SESSION_SECRET_KEY": "sess-123"},
            {"K_SERVICE": "search-silo-api", "VAULT_ENCRYPTION_KEY": "search-silo-dev-key"},
        ):
            with self.subTest(env=prod_env):
                with patch.dict(os.environ, prod_env, clear=True):
                    with self.assertRaises(RuntimeError):
                        cloud_vault.encrypt_value({"secret": "x"})
                    with self.assertRaises(RuntimeError):
                        cloud_vault.decrypt_value("fernet:abc")

        # 2. Dedicated VAULT_ENCRYPTION_KEY is separate from SEARCH_SILO_API_TOKEN
        with patch.dict(
            os.environ,
            {"VAULT_ENCRYPTION_KEY": "dedicated-vault-key-v1", "SEARCH_SILO_API_TOKEN": "bearer-tok"},
            clear=True,
        ):
            cipher = cloud_vault.encrypt_value("my-serper-secret")
            self.assertEqual(cloud_vault.decrypt_value(cipher), "my-serper-secret")

        # Token alone cannot encrypt or decrypt vault credentials
        with patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": "bearer-tok"}, clear=True):
            with self.assertRaises(RuntimeError):
                cloud_vault.encrypt_value("should-fail")
            with self.assertRaises(Exception):
                cloud_vault.decrypt_value(cipher)

        # 3. Seamless key rotation: legacy ciphertext under SESSION_SECRET_KEY decrypts read-only
        with patch.dict(os.environ, {"SESSION_SECRET_KEY": "old-session-secret"}, clear=True):
            legacy_cipher = cloud_vault.encrypt_value("legacy-api-key")

        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "VAULT_ENCRYPTION_KEY": "new-dedicated-vault-key",
                "SESSION_SECRET_KEY": "old-session-secret",
            },
            clear=True,
        ):
            # Read-only fallback decrypts legacy ciphertext
            self.assertEqual(cloud_vault.decrypt_value(legacy_cipher), "legacy-api-key")
            # New encryptions use VAULT_ENCRYPTION_KEY, not SESSION_SECRET_KEY
            new_cipher = cloud_vault.encrypt_value("fresh-api-key")

        with patch.dict(
            os.environ,
            {"K_SERVICE": "search-silo-api", "VAULT_ENCRYPTION_KEY": "new-dedicated-vault-key"},
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(new_cipher), "fresh-api-key")

    def test_s6_decrypt_errors_are_logged_and_surfaced(self) -> None:
        st = Store(self.db_path)
        try:
            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "key-alpha"}, clear=True):
                cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", "serper-secret")

            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "wrong-key-beta"}, clear=True):
                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR) as cm:
                    val = cloud_vault.get_secret(st, "keys", "SERPER_API_KEY")
                self.assertIsNone(val)
                self.assertTrue(any("SERPER_API_KEY" in line for line in cm.output))
                errs = cloud_vault.last_decrypt_errors()
                self.assertTrue(any(e["section"] == "keys" and e["name"] == "SERPER_API_KEY" for e in errs))

                with self.assertRaises(Exception):
                    cloud_vault.get_secret(st, "keys", "SERPER_API_KEY", raise_on_error=True)

                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR):
                    loaded = cloud_vault.sync_cloud_credentials_to_env(st)
                    self.assertEqual(loaded, [])

                with self.assertRaises(Exception):
                    cloud_vault.sync_cloud_credentials_to_env(st, strict=True)
        finally:
            st.close()

    # ---------------------------------------------------------------- S10

    def test_s10_outbound_calls_refuse_redirects_without_forwarding_credentials(self) -> None:
        for code in (302, 307):
            with self.subTest(redirect_code=code), _CaptureServer(status_code=code) as srv:
                # 1. fastapi_llm.list_frontier_models & chat_completion
                with patch.dict(
                    os.environ,
                    {
                        "STATELESS_LLM_PROXY_URL": f"{srv.redirect_url}/v1",
                        "STATELESS_LLM_PROXY_API_KEY": "super-secret-proxy-key",
                    },
                    clear=True,
                ):
                    fastapi_llm._CACHE["models"] = []
                    with self.assertRaises(ProviderError) as ctx1:
                        fastapi_llm.list_frontier_models(force_refresh=True)
                    self.assertEqual(ctx1.exception.status, code)

                    with self.assertRaises(ProviderError) as ctx2:
                        fastapi_llm.chat_completion("claude-opus-5-5", "hello", timeout=5.0)
                    self.assertEqual(ctx2.exception.status, code)

                # 2. silo_mapper.trigger_langflow
                with patch.dict(
                    os.environ,
                    {"LANGFLOW_URL": srv.redirect_url, "LANGFLOW_API_KEY": "super-secret-langflow-key"},
                    clear=True,
                ):
                    with self.assertRaises(urllib.error.HTTPError) as ctx3:
                        silo_mapper.trigger_langflow("flow-123", "hello", timeout=5.0)
                    self.assertEqual(ctx3.exception.code, code)

                # 3. langfuse_tracer._post_batch
                ok = langfuse_tracer._post_batch(
                    srv.redirect_url,
                    "pk-lf-secret",
                    "sk-lf-secret",
                    [{"id": "1", "type": "trace-create"}],
                    timeout=5.0,
                )
                self.assertFalse(ok)

                # Target server must NEVER have received any redirected request or credential header
                self.assertEqual(srv.target_requests, [])


if __name__ == "__main__":
    unittest.main()
