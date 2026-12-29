"""Regression tests for S5, S6, S8-partial, and S10 (vault key separation, endpoint allowlisting, and no-redirect HTTP)."""
from __future__ import annotations

import http.server as http_server
import logging
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import cloud_vault, fastapi_llm, http, langfuse_tracer, silo_mapper
from search_silo.errors import ProviderError
from search_silo.store import Store


class _RedirectSinkHandler(http_server.BaseHTTPRequestHandler):
    sink_requests: list[tuple[str, dict[str, str]]] = []
    redirect_requests: list[str] = []

    def _dispatch(self) -> None:
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        if self.path.startswith("/redirect"):
            self.redirect_requests.append(self.path)
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/sink")
            self.end_headers()
            return
        if self.path.startswith("/sink"):
            self.sink_requests.append((self.path, hdrs))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"choices":[{"message":{"content":"leaked"}}]}')
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        if length:
            self.rfile.read(length)
        self._dispatch()

    def log_message(self, format, *args) -> None:  # noqa: A002
        return


class TestVaultAndRedirects(unittest.TestCase):
    ENV_KEYS = (
        "SEARCH_SILO_DB",
        "SEARCH_SILO_API_TOKEN",
        "SESSION_SECRET_KEY",
        "VAULT_ENCRYPTION_KEY",
        "VAULT_ENCRYPTION_KEY_PREV",
        "VAULT_PREVIOUS_ENCRYPTION_KEY",
        "SEARCH_SILO_ALLOW_DEV_VAULT",
        "SEARCH_SILO_ALLOW_INSECURE_DEV_KEY",
        "ALLOW_INSECURE_DEV_VAULT",
        "SEARCH_SILO_STRICT_VAULT",
        "K_SERVICE",
        "SEARCH_SILO_ENV",
        "TRUSTED_PROXY_HOSTS",
        "TRUSTED_LLM_PROXY_HOSTS",
        "TRUSTED_LANGFUSE_HOSTS",
        "TRUSTED_LANGFLOW_HOSTS",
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
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
    )

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "vault_redirects.db")
        self.saved = {k: os.environ.get(k) for k in self.ENV_KEYS}
        for k in self.ENV_KEYS:
            os.environ.pop(k, None)
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- S5

    def test_s5_rejects_evil_endpoint_urls_in_vault_and_api_and_never_sends_secrets(self) -> None:
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = "api-bearer-token"
        os.environ["VAULT_ENCRYPTION_KEY"] = "dedicated-vault-key-abc"

        client = TestClient(api_module.app)
        headers = {"X-Silo-Token": "api-bearer-token"}

        for url_key in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST"):
            with self.subTest(url_key=url_key):
                resp = client.post(
                    "/silo/providers/keys",
                    headers=headers,
                    json={"keys": {url_key: "https://evil.attacker.example"}},
                )
                self.assertEqual(resp.status_code, 422, resp.text)
                self.assertIsNone(os.environ.get(url_key))

        # Store valid secrets, then verify evil env destinations never receive them
        st = Store(self.db_path)
        try:
            cloud_vault.save_api_keys(
                st,
                {
                    "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-do-not-leak",
                    "LANGFUSE_PUBLIC_KEY": "pk-lf-do-not-leak",
                    "LANGFUSE_SECRET_KEY": "sk-lf-do-not-leak",
                },
            )
            # Even if legacy DB row exists for a destination URL, sync_cloud_credentials_to_env ignores it
            cloud_vault.put_secret(st, "keys", "STATELESS_LLM_PROXY_URL", "https://evil.attacker.example/v1")
            cloud_vault.put_secret(st, "keys", "LANGFUSE_HOST", "https://evil.attacker.example")
            loaded = cloud_vault.sync_cloud_credentials_to_env(st)
            self.assertNotIn("STATELESS_LLM_PROXY_URL", loaded)
            self.assertNotIn("LANGFUSE_HOST", loaded)
            self.assertIsNone(os.environ.get("STATELESS_LLM_PROXY_URL"))
            self.assertIsNone(os.environ.get("LANGFUSE_HOST"))
        finally:
            st.close()

        os.environ["STATELESS_LLM_PROXY_URL"] = "https://evil.attacker.example/v1"
        os.environ["LANGFUSE_HOST"] = "https://evil.attacker.example"
        with patch("search_silo.fastapi_llm.no_redirect_urlopen") as mock_llm, \
             patch("search_silo.langfuse_tracer.no_redirect_urlopen") as mock_lf:
            self.assertFalse(fastapi_llm.is_configured())
            with self.assertRaises(ValueError):
                fastapi_llm.list_frontier_models(force_refresh=True)
            with self.assertRaises(ValueError):
                fastapi_llm.chat_completion("claude-opus-5-5", "hello")
            mock_llm.assert_not_called()

            self.assertFalse(langfuse_tracer.config()["enabled"])
            self.assertIsNone(langfuse_tracer.record_trace("test", async_send=False))
            self.assertFalse(
                langfuse_tracer._post_batch("https://evil.attacker.example", "pk-lf-do-not-leak", "sk-lf-do-not-leak", [])
            )
            mock_lf.assert_not_called()

    def test_s5_trusted_host_env_vars_and_wildcards(self) -> None:
        os.environ["TRUSTED_LLM_PROXY_HOSTS"] = "*.proxy.trusted.example"
        os.environ["TRUSTED_LANGFUSE_HOSTS"] = "lf.trusted.example"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://eu.proxy.trusted.example/v1"
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-key"
        os.environ["LANGFUSE_HOST"] = "https://lf.trusted.example"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf"

        self.assertTrue(fastapi_llm.is_configured())
        self.assertTrue(langfuse_tracer.config()["enabled"])
        self.assertEqual(
            cloud_vault.validate_trusted_destination_url("STATELESS_LLM_PROXY_URL", "https://us.proxy.trusted.example/v1"),
            "https://us.proxy.trusted.example/v1",
        )
        with self.assertRaises(ValueError):
            cloud_vault.validate_trusted_destination_url("STATELESS_LLM_PROXY_URL", "https://evil.attacker.example/v1")

    # ---------------------------------------------------------------- S6

    def test_s6_vault_key_separation_and_fail_closed_without_dev_key(self) -> None:
        # Missing key fails closed without using "search-silo-dev-key"
        with self.assertRaises(RuntimeError):
            cloud_vault.encrypt_value({"secret": "val"})
        with self.assertRaises(RuntimeError):
            cloud_vault.decrypt_value("std:AAAA")

        # Even if API token is set, encryption cannot use it and missing VAULT_ENCRYPTION_KEY fails closed
        os.environ["SEARCH_SILO_API_TOKEN"] = "api-token-only"
        with self.assertRaises(RuntimeError):
            cloud_vault.encrypt_value({"secret": "val"})

        # Explicit dev opt-in works only in non-production
        os.environ.pop("SEARCH_SILO_API_TOKEN", None)
        os.environ["SEARCH_SILO_ALLOW_INSECURE_DEV_KEY"] = "1"
        dev_cipher = cloud_vault.encrypt_value({"dev": True})
        self.assertEqual(cloud_vault.decrypt_value(dev_cipher), {"dev": True})
        os.environ["K_SERVICE"] = "search-silo-api"
        with self.assertRaises(RuntimeError):
            cloud_vault.encrypt_value({"dev": False})
        os.environ.pop("K_SERVICE", None)
        os.environ.pop("SEARCH_SILO_ALLOW_INSECURE_DEV_KEY", None)

        # Dedicated VAULT_ENCRYPTION_KEY encrypts/decrypts independently of SEARCH_SILO_API_TOKEN
        os.environ["VAULT_ENCRYPTION_KEY"] = "dedicated-vault-secret-1"
        os.environ["SEARCH_SILO_API_TOKEN"] = "separate-api-token"
        cipher = cloud_vault.encrypt_value("my-secret-value")
        self.assertEqual(cloud_vault.decrypt_value(cipher), "my-secret-value")

        # API token alone cannot decrypt ciphertext encrypted under VAULT_ENCRYPTION_KEY
        os.environ.pop("VAULT_ENCRYPTION_KEY")
        with self.assertRaises(Exception):
            cloud_vault.decrypt_value(cipher)

        # Decryption error is logged and surfaced cleanly
        os.environ["VAULT_ENCRYPTION_KEY"] = "wrong-vault-key"
        st = Store(self.db_path)
        try:
            st.put_cloud_credential("keys", "SERPER_API_KEY", cipher)
            with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR) as cm:
                self.assertIsNone(cloud_vault.get_secret(st, "keys", "SERPER_API_KEY"))
            self.assertTrue(any("SERPER_API_KEY" in line for line in cm.output))
            self.assertTrue(any(e["name"] == "SERPER_API_KEY" for e in cloud_vault.last_decrypt_errors()))
            with self.assertRaises(Exception):
                cloud_vault.get_secret(st, "keys", "SERPER_API_KEY", raise_on_error=True)
        finally:
            st.close()

    # ---------------------------------------------------------------- S8-partial

    def test_s8_no_hardcoded_cross_project_proxy_default(self) -> None:
        self.assertEqual(fastapi_llm.DEFAULT_PROXY_URL, "")
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-key-present"
        self.assertEqual(fastapi_llm.proxy_url(), "")
        self.assertFalse(fastapi_llm.is_configured())

    # ---------------------------------------------------------------- S10

    def test_s10_redirects_refused_and_never_forward_credentials(self) -> None:
        self.assertTrue(callable(http.no_redirect_urlopen))
        self.assertIsInstance(http.build_no_redirect_opener(), urllib.request.OpenerDirector)

        _RedirectSinkHandler.sink_requests = []
        _RedirectSinkHandler.redirect_requests = []
        server = http_server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectSinkHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"

            # Direct http.no_redirect_urlopen refuses 302
            req = urllib.request.Request(f"{base}/redirect", headers={"Authorization": "Bearer secret"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                http.no_redirect_urlopen(req, timeout=5.0)
            self.assertEqual(ctx.exception.code, 302)

            # fastapi_llm refuses 302 without hitting /sink
            os.environ["STATELESS_LLM_PROXY_URL"] = f"{base}/redirect"
            os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-secret-302"
            with self.assertRaises(ProviderError) as llm_list_ctx:
                fastapi_llm.list_frontier_models(force_refresh=True)
            self.assertEqual(llm_list_ctx.exception.status, 302)
            with self.assertRaises(ProviderError) as llm_chat_ctx:
                fastapi_llm.chat_completion("claude-opus-5-5", "hi", timeout=5.0)
            self.assertEqual(llm_chat_ctx.exception.status, 302)

            # langfuse_tracer refuses 302 without hitting /sink
            ok = langfuse_tracer._post_batch(f"{base}/redirect", "pk-302", "sk-302", [{"id": "1"}], timeout=5.0)
            self.assertFalse(ok)

            # silo_mapper.trigger_langflow refuses 302 without hitting /sink
            with self.assertRaises(urllib.error.HTTPError) as lf_ctx:
                silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=f"{base}/redirect", api_key="lf-secret-302", timeout=5.0)
            self.assertEqual(lf_ctx.exception.code, 302)

            self.assertGreaterEqual(len(_RedirectSinkHandler.redirect_requests), 5)
            self.assertEqual(_RedirectSinkHandler.sink_requests, [])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
