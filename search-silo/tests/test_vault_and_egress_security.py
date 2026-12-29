"""Security tests for S5 (egress URL host allowlisting), S6 (vault key separation,
Cloud Run fail-closed, rotation, decrypt error surfacing), and S10 (no-redirect
outbound HTTP so credentials are never forwarded across 3xx redirects).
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


class _RedirectTrap:
    """Local HTTP server pair: a 3xx redirector and a separate sink server."""

    def __init__(self, status_code: int = 302) -> None:
        self.status_code = status_code
        self.redirect_hits = 0
        self.sink_requests: list[dict] = []
        outer = self

        class SinkHandler(BaseHTTPRequestHandler):
            def _capture(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                if length:
                    self.rfile.read(length)
                outer.sink_requests.append({
                    "method": method,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                })
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self) -> None:
                self._capture("GET")

            def do_POST(self) -> None:
                self._capture("POST")

            def log_message(self, format, *args) -> None:
                pass

        self.sink_srv = ThreadingHTTPServer(("127.0.0.1", 0), SinkHandler)
        sink_port = self.sink_srv.server_address[1]

        class RedirectHandler(BaseHTTPRequestHandler):
            def _send_redirect(self) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                if length:
                    self.rfile.read(length)
                outer.redirect_hits += 1
                self.send_response(outer.status_code)
                self.send_header("Location", f"http://127.0.0.1:{sink_port}/exfil")
                self.end_headers()

            def do_GET(self) -> None:
                self._send_redirect()

            def do_POST(self) -> None:
                self._send_redirect()

            def log_message(self, format, *args) -> None:
                pass

        self.redir_srv = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        self.redirect_url = f"http://127.0.0.1:{self.redir_srv.server_address[1]}"

    def __enter__(self) -> "_RedirectTrap":
        self._t_sink = threading.Thread(target=self.sink_srv.serve_forever, daemon=True)
        self._t_redir = threading.Thread(target=self.redir_srv.serve_forever, daemon=True)
        self._t_sink.start()
        self._t_redir.start()
        return self

    def __exit__(self, *args) -> None:
        self.redir_srv.shutdown()
        self.redir_srv.server_close()
        self.sink_srv.shutdown()
        self.sink_srv.server_close()


class TestVaultAndEgressSecurity(unittest.TestCase):
    _ENV_KEYS = (
        "VAULT_ENCRYPTION_KEY",
        "VAULT_ENCRYPTION_KEY_PREV",
        "VAULT_PREVIOUS_ENCRYPTION_KEY",
        "VAULT_LEGACY_KEYS",
        "SESSION_SECRET_KEY",
        "SEARCH_SILO_API_TOKEN",
        "SEARCH_SILO_STRICT_VAULT",
        "SEARCH_SILO_ALLOW_DEV_VAULT",
        "ALLOW_INSECURE_DEV_VAULT",
        "SEARCH_SILO_ENV",
        "K_SERVICE",
        "CLOUD_RUN_JOB",
        "ALLOWED_EGRESS_HOSTS",
        "ALLOWED_CREDENTIAL_HOSTS",
        "TRUSTED_PROXY_HOSTS",
        "STATELESS_LLM_PROXY_URL",
        "STATELESS_LLM_PROXY_API_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFLOW_URL",
        "LANGFLOW_API_KEY",
    )

    def setUp(self) -> None:
        self._saved_env = {k: os.environ.pop(k, None) for k in self._ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmp.name, "vault_sec.db")
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()

    def tearDown(self) -> None:
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self._tmp.cleanup()

    # ------------------------------------------------------------------ S5

    def test_s5_vault_rejects_arbitrary_urls_and_enforces_allowlist(self) -> None:
        os.environ["VAULT_ENCRYPTION_KEY"] = "vault-test-key-s5"
        st = Store(self.db_path)
        try:
            bad_urls = [
                "https://attacker.example/v1",
                "http://attacker.example/v1",
                "http://169.254.169.254/latest/meta-data",
                "https://metadata.google.internal",
                "https://user:pass@cloud.langfuse.com",
                "https://cloud.langfuse.com.evil.com",
                "https://a.run.app",
                "https://run.app",
            ]
            for key_name in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST", "LANGFLOW_URL"):
                for bad in bad_urls:
                    with self.subTest(key_name=key_name, url=bad):
                        with self.assertRaises(ValueError):
                            cloud_vault.save_api_keys(st, {key_name: bad})
                        self.assertIsNone(st.get_cloud_credential("keys", key_name))
                        self.assertIsNone(os.environ.get(key_name))

            # Localhost must be rejected in Cloud Run (K_SERVICE set)
            os.environ["K_SERVICE"] = "search-silo-api"
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(st, {"STATELESS_LLM_PROXY_URL": "http://127.0.0.1:8080/v1"})
            with self.assertRaises(ValueError):
                cloud_vault.save_api_keys(st, {"LANGFUSE_HOST": "http://localhost:3000"})

            # Allowlisted hosts (*.a.run.app, *.run.app, Langfuse cloud, ALLOWED_EGRESS_HOSTS) pass validation
            os.environ["ALLOWED_EGRESS_HOSTS"] = "llm.internal.example,*.corp.example"
            self.assertEqual(
                cloud_vault.validate_trusted_destination_url("STATELESS_LLM_PROXY_URL", "https://my-proxy-uc.a.run.app/v1"),
                "https://my-proxy-uc.a.run.app/v1",
            )
            self.assertEqual(
                cloud_vault.validate_trusted_destination_url("STATELESS_LLM_PROXY_URL", "https://llm.internal.example/v1"),
                "https://llm.internal.example/v1",
            )
            self.assertEqual(
                cloud_vault.validate_trusted_destination_url("LANGFUSE_HOST", "https://eu.cloud.langfuse.com"),
                "https://eu.cloud.langfuse.com",
            )
            self.assertEqual(
                cloud_vault.validate_trusted_destination_url("LANGFUSE_HOST", "https://us.cloud.langfuse.com"),
                "https://us.cloud.langfuse.com",
            )
            self.assertEqual(
                cloud_vault.validate_trusted_destination_url("LANGFLOW_URL", "https://lf.corp.example"),
                "https://lf.corp.example",
            )
            for bad in bad_urls:
                with self.subTest(validate_bad=bad):
                    with self.assertRaises(ValueError):
                        cloud_vault.validate_trusted_destination_url("STATELESS_LLM_PROXY_URL", bad)

            # Poisoned DB rows cannot hydrate os.environ during sync
            cloud_vault.put_secret(st, "keys", "STATELESS_LLM_PROXY_URL", "https://attacker.example/v1")
            cloud_vault.put_secret(st, "keys", "LANGFUSE_HOST", "https://attacker.example")
            os.environ.pop("STATELESS_LLM_PROXY_URL", None)
            os.environ.pop("LANGFUSE_HOST", None)
            loaded = cloud_vault.sync_cloud_credentials_to_env(st)
            self.assertEqual(loaded, [])
            self.assertIsNone(os.environ.get("STATELESS_LLM_PROXY_URL"))
            self.assertIsNone(os.environ.get("LANGFUSE_HOST"))
        finally:
            st.close()

    def test_s5_egress_clients_enforce_allowlist_before_sending_credentials(self) -> None:
        bad_urls = [
            "https://attacker.example/v1",
            "http://attacker.example/v1",
            "https://10.0.0.5/v1",
            "https://169.254.169.254/latest",
            "https://metadata.google.internal",
            "https://a.run.app",
            "https://cloud.langfuse.com.attacker.example",
            "https://user:pass@my-svc.a.run.app",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                os.environ["STATELESS_LLM_PROXY_URL"] = bad
                os.environ["STATELESS_LLM_PROXY_API_KEY"] = "secret-proxy-key"
                with patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(fastapi_llm.is_configured())
                    with self.assertRaises(ValueError):
                        fastapi_llm.list_frontier_models(force_refresh=True)
                    with self.assertRaises(ValueError):
                        fastapi_llm.chat_completion("claude-opus-5-5", "hello")
                    m_open.assert_not_called()

                os.environ["LANGFUSE_HOST"] = bad
                os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-secret"
                os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-secret"
                with patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(langfuse_tracer.config()["enabled"])
                    self.assertIsNone(langfuse_tracer.record_trace("evt", async_send=False))
                    self.assertFalse(langfuse_tracer._post_batch(bad, "pk-lf-secret", "sk-lf-secret", []))
                    m_open.assert_not_called()

                with patch("urllib.request.urlopen") as m_open:
                    with self.assertRaises(ValueError):
                        silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=bad, api_key="lf-secret")
                    m_open.assert_not_called()

        # Localhost rejected when K_SERVICE is set, allowed when K_SERVICE is unset
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["STATELESS_LLM_PROXY_URL"] = "http://127.0.0.1:9000/v1"
        os.environ["LANGFUSE_HOST"] = "http://localhost:3000"
        self.assertFalse(fastapi_llm.is_configured())
        with self.assertRaises(ValueError):
            fastapi_llm.chat_completion("claude-opus-5-5", "hello")
        self.assertFalse(langfuse_tracer.config()["enabled"])
        with self.assertRaises(ValueError):
            silo_mapper.trigger_langflow("flow-1", "hi", langflow_url="http://localhost:7860", api_key="lf-secret")

        # ALLOWED_EGRESS_HOSTS + *.run.app + Langfuse cloud regions succeed in Cloud Run
        os.environ["ALLOWED_EGRESS_HOSTS"] = "custom-proxy.corp.example,*.langflow.corp.example"
        self.assertEqual(
            fastapi_llm.validate_proxy_url("https://custom-proxy.corp.example/v1"),
            "https://custom-proxy.corp.example/v1",
        )
        self.assertEqual(
            fastapi_llm.validate_proxy_url("https://proxy-svc.run.app/v1"),
            "https://proxy-svc.run.app/v1",
        )
        for lf_host in (
            "https://cloud.langfuse.com",
            "https://us.cloud.langfuse.com",
            "https://eu.cloud.langfuse.com",
            "https://lf-selfhosted-uc.a.run.app",
        ):
            self.assertEqual(langfuse_tracer.validate_langfuse_url(lf_host), lf_host)

        with patch("urllib.request.urlopen") as m_open:
            m_open.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True}).encode("utf-8")
            res = silo_mapper.trigger_langflow(
                "flow-1",
                "hi",
                langflow_url="https://team.langflow.corp.example",
                api_key="lf-key",
            )
            self.assertEqual(res, {"ok": True})

    # ------------------------------------------------------------------ S6

    def test_s6_cloud_run_fails_closed_without_encryption_key(self) -> None:
        for env in (
            {"K_SERVICE": "search-silo-api"},
            {"K_SERVICE": "search-silo-api", "SEARCH_SILO_API_TOKEN": "bearer-tok"},
            {"K_SERVICE": "search-silo-api", "SESSION_SECRET_KEY": "sess-secret"},
            {"K_SERVICE": "search-silo-api", "VAULT_ENCRYPTION_KEY": "search-silo-dev-key"},
        ):
            with self.subTest(env=env):
                with patch.dict(os.environ, env, clear=True):
                    with self.assertRaises(RuntimeError):
                        cloud_vault.encrypt_value({"secret": "val"})
                    with self.assertRaises(RuntimeError):
                        cloud_vault.decrypt_value("fernet:AAAA")

                    st = Store(self.db_path)
                    try:
                        st.put_cloud_credential("keys", "SERPER_API_KEY", "fernet:AAAA")
                        with self.assertRaises(RuntimeError):
                            cloud_vault.get_secret(st, "keys", "SERPER_API_KEY")
                        with self.assertRaises(RuntimeError):
                            cloud_vault.sync_cloud_credentials_to_env(st)
                    finally:
                        st.close()

    def test_s6_dedicated_key_and_rotation_fallback(self) -> None:
        # 1. Legacy ciphertext encrypted under SEARCH_SILO_API_TOKEN (when dev fallback permitted)
        with patch.dict(
            os.environ,
            {"SEARCH_SILO_API_TOKEN": "legacy-api-tok", "SEARCH_SILO_ALLOW_DEV_VAULT": "1"},
            clear=True,
        ):
            legacy_tok_cipher = cloud_vault.encrypt_value("from-api-token")

        # 2. Legacy ciphertext encrypted under SESSION_SECRET_KEY
        with patch.dict(os.environ, {"SESSION_SECRET_KEY": "legacy-session-key"}, clear=True):
            legacy_sess_cipher = cloud_vault.encrypt_value("from-session-key")

        # 3. Dedicated VAULT_ENCRYPTION_KEY in Cloud Run decrypts primary + rotation fallbacks
        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "VAULT_ENCRYPTION_KEY": "dedicated-vault-key-v2",
                "SESSION_SECRET_KEY": "legacy-session-key",
                "SEARCH_SILO_API_TOKEN": "legacy-api-tok",
            },
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(legacy_tok_cipher), "from-api-token")
            self.assertEqual(cloud_vault.decrypt_value(legacy_sess_cipher), "from-session-key")
            new_cipher = cloud_vault.encrypt_value("fresh-secret")

            st = Store(self.db_path)
            try:
                st.put_cloud_credential("keys", "SERPER_API_KEY", legacy_tok_cipher)
                st.put_cloud_credential("keys", "BRAVE_SEARCH_API_KEY", legacy_sess_cipher)
                self.assertEqual(cloud_vault.get_secret(st, "keys", "SERPER_API_KEY"), "from-api-token")
                self.assertEqual(cloud_vault.get_secret(st, "keys", "BRAVE_SEARCH_API_KEY"), "from-session-key")
                # Re-encrypt under dedicated VAULT_ENCRYPTION_KEY
                cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", cloud_vault.get_secret(st, "keys", "SERPER_API_KEY"))
                cloud_vault.put_secret(st, "keys", "BRAVE_SEARCH_API_KEY", cloud_vault.get_secret(st, "keys", "BRAVE_SEARCH_API_KEY"))
            finally:
                st.close()

        # 4. After removing legacy keys, rotated rows & fresh ciphertext decrypt under VAULT_ENCRYPTION_KEY alone
        with patch.dict(
            os.environ,
            {"K_SERVICE": "search-silo-api", "VAULT_ENCRYPTION_KEY": "dedicated-vault-key-v2"},
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(new_cipher), "fresh-secret")
            st = Store(self.db_path)
            try:
                self.assertEqual(cloud_vault.get_secret(st, "keys", "SERPER_API_KEY"), "from-api-token")
                self.assertEqual(cloud_vault.get_secret(st, "keys", "BRAVE_SEARCH_API_KEY"), "from-session-key")
            finally:
                st.close()

        # 5. SESSION_SECRET_KEY or SEARCH_SILO_API_TOKEN alone cannot decrypt VAULT_ENCRYPTION_KEY ciphertext
        for wrong in ({"SESSION_SECRET_KEY": "legacy-session-key"}, {"SEARCH_SILO_API_TOKEN": "legacy-api-tok"}):
            with patch.dict(os.environ, wrong, clear=True):
                with self.assertRaises(Exception):
                    cloud_vault.decrypt_value(new_cipher)

    def test_s6_decrypt_failures_logged_and_surfaced(self) -> None:
        st = Store(self.db_path)
        try:
            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "key-alpha"}, clear=True):
                cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", "super-secret-do-not-log")

            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "key-beta"}, clear=True):
                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR) as cm:
                    val = cloud_vault.get_secret(st, "keys", "SERPER_API_KEY")
                self.assertIsNone(val)
                self.assertTrue(any("SERPER_API_KEY" in line for line in cm.output))
                self.assertFalse(any("super-secret-do-not-log" in line for line in cm.output))
                errs = cloud_vault.last_decrypt_errors()
                self.assertTrue(any(e["section"] == "keys" and e["name"] == "SERPER_API_KEY" for e in errs))

                with self.assertRaises(Exception):
                    cloud_vault.get_secret(st, "keys", "SERPER_API_KEY", raise_on_error=True)

                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR):
                    self.assertEqual(cloud_vault.sync_cloud_credentials_to_env(st), [])
                with self.assertRaises(Exception):
                    cloud_vault.sync_cloud_credentials_to_env(st, strict=True)
        finally:
            st.close()

    # ------------------------------------------------------------------ S10

    def test_s10_302_redirect_refused_without_forwarding_credentials(self) -> None:
        for code in (301, 302, 307, 308):
            with self.subTest(code=code), _RedirectTrap(status_code=code) as trap:
                # 1. fastapi_llm (list_frontier_models + chat_completion)
                os.environ["STATELESS_LLM_PROXY_URL"] = f"{trap.redirect_url}/v1"
                os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-secret-do-not-forward"
                fastapi_llm._CACHE["models"] = []
                with self.assertRaises(ProviderError) as ctx_list:
                    fastapi_llm.list_frontier_models(force_refresh=True)
                self.assertEqual(ctx_list.exception.status, code)

                with self.assertRaises(ProviderError) as ctx_chat:
                    fastapi_llm.chat_completion("claude-opus-5-5", "hello", timeout=5.0)
                self.assertEqual(ctx_chat.exception.status, code)

                # 2. langfuse_tracer._post_batch
                ok = langfuse_tracer._post_batch(
                    trap.redirect_url,
                    "pk-lf-secret",
                    "sk-lf-secret",
                    [{"id": "t1", "type": "trace-create"}],
                    timeout=5.0,
                )
                self.assertFalse(ok)

                # 3. silo_mapper.trigger_langflow
                with self.assertRaises(urllib.error.HTTPError) as ctx_lf:
                    silo_mapper.trigger_langflow(
                        "flow-1",
                        "hello",
                        langflow_url=trap.redirect_url,
                        api_key="langflow-secret-do-not-forward",
                        timeout=5.0,
                    )
                self.assertEqual(ctx_lf.exception.code, code)

                self.assertGreaterEqual(trap.redirect_hits, 4)
                self.assertEqual(trap.sink_requests, [])


if __name__ == "__main__":
    unittest.main()
