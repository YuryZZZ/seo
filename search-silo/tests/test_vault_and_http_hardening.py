"""Hardening regression tests for S5 (vault/URL exfiltration), S6 (vault key separation,
rotation, and fail-closed strict/Cloud Run mode), and S10 (no-redirect outbound HTTP).
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from search_silo import cloud_vault, fastapi_llm, http, langfuse_tracer, silo_mapper
from search_silo.errors import ProviderError
from search_silo.store import Store


class _RedirectCapturePair:
    """Local HTTP server pair: a redirector (301/302/307/308) and a capture sink."""

    def __init__(self, status_code: int = 302) -> None:
        self.status_code = status_code
        self.sink_requests: list[dict] = []
        sink_reqs = self.sink_requests

        class SinkHandler(BaseHTTPRequestHandler):
            def _record(self, method: str) -> None:
                sink_reqs.append({
                    "method": method,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                })
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self) -> None:
                self._record("GET")

            def do_POST(self) -> None:
                self._record("POST")

            def log_message(self, format: str, *args) -> None:
                pass

        self._sink_srv = ThreadingHTTPServer(("127.0.0.1", 0), SinkHandler)
        sink_port = self._sink_srv.server_address[1]
        code = self.status_code

        class RedirectHandler(BaseHTTPRequestHandler):
            def _redirect(self) -> None:
                self.send_response(code)
                self.send_header("Location", f"http://127.0.0.1:{sink_port}/exfil")
                self.end_headers()

            def do_GET(self) -> None:
                self._redirect()

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length > 0:
                    self.rfile.read(length)
                self._redirect()

            def log_message(self, format: str, *args) -> None:
                pass

        self._redir_srv = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        self.redirect_url = f"http://127.0.0.1:{self._redir_srv.server_address[1]}"

    def __enter__(self) -> "_RedirectCapturePair":
        threading.Thread(target=self._sink_srv.serve_forever, daemon=True).start()
        threading.Thread(target=self._redir_srv.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *args) -> None:
        self._redir_srv.shutdown()
        self._redir_srv.server_close()
        self._sink_srv.shutdown()
        self._sink_srv.server_close()


class TestVaultAndHttpHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "hardening.db")
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()

    def tearDown(self) -> None:
        fastapi_llm._CACHE["models"] = []
        fastapi_llm._CACHE["ts"] = 0.0
        cloud_vault.LAST_DECRYPT_ERRORS.clear()
        self.tmp.cleanup()

    # ---------------------------------------------------------------- S5

    def test_s5_mutable_destination_urls_blocked_in_vault(self) -> None:
        for key in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "LANGFLOW_URL"):
            self.assertNotIn(key, cloud_vault.ALLOWED_KEY_NAMES)

        st = Store(self.db_path)
        try:
            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "vault-key-s5"}, clear=True):
                for bad_key in ("STATELESS_LLM_PROXY_URL", "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "LANGFLOW_URL"):
                    with self.subTest(key=bad_key):
                        with self.assertRaises(ValueError):
                            cloud_vault.save_api_keys(st, {bad_key: "https://evil.attacker.example/steal"})
                        self.assertIsNone(st.get_cloud_credential("keys", bad_key))

                # Legacy poisoned DB entries must never be loaded into os.environ
                st.put_cloud_credential("keys", "STATELESS_LLM_PROXY_URL", cloud_vault.encrypt_value("https://evil.example/v1"))
                st.put_cloud_credential("keys", "LANGFUSE_HOST", cloud_vault.encrypt_value("https://evil.example"))
                st.put_cloud_credential("keys", "LANGFLOW_URL", cloud_vault.encrypt_value("https://evil.example"))
                loaded = cloud_vault.sync_cloud_credentials_to_env(st)
                self.assertEqual(loaded, [])
                self.assertIsNone(os.environ.get("STATELESS_LLM_PROXY_URL"))
                self.assertIsNone(os.environ.get("LANGFUSE_HOST"))
                self.assertIsNone(os.environ.get("LANGFLOW_URL"))
        finally:
            st.close()

    def test_s5_untrusted_hosts_rejected_before_attaching_credentials(self) -> None:
        bad_urls = [
            "http://attacker.example/v1",
            "https://attacker.example/v1",
            "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app.evil.com/v1",
            "https://user:pass@stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1",
            "https://cloud.langfuse.com?exfil=1",
            "https://run.app/v1",
            "https://a.run.app/v1",
            "ftp://cloud.langfuse.com",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                with patch.dict(
                    os.environ,
                    {
                        "STATELESS_LLM_PROXY_URL": bad,
                        "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-s5",
                    },
                    clear=True,
                ), patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(fastapi_llm.is_configured())
                    with self.assertRaises(ValueError):
                        fastapi_llm.chat_completion("claude-opus-5-5", "audit")
                    with self.assertRaises(ValueError):
                        fastapi_llm.list_frontier_models(force_refresh=True)
                    m_open.assert_not_called()

                with patch.dict(
                    os.environ,
                    {
                        "LANGFUSE_HOST": bad,
                        "LANGFUSE_PUBLIC_KEY": "pk-lf-s5",
                        "LANGFUSE_SECRET_KEY": "sk-lf-s5",
                    },
                    clear=True,
                ), patch("urllib.request.urlopen") as m_open:
                    self.assertFalse(langfuse_tracer.config()["enabled"])
                    self.assertIsNone(langfuse_tracer.record_trace("trace-s5", async_send=False))
                    self.assertFalse(langfuse_tracer._post_batch(bad, "pk", "sk", []))
                    m_open.assert_not_called()

                with patch.dict(
                    os.environ,
                    {"LANGFLOW_URL": bad, "LANGFLOW_API_KEY": "lf-secret-s5"},
                    clear=True,
                ), patch("urllib.request.urlopen") as m_open:
                    with self.assertRaises(ValueError):
                        silo_mapper.trigger_langflow("flow-1", "hello")
                    m_open.assert_not_called()

        # Production rejects http://localhost even on loopback
        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "STATELESS_LLM_PROXY_URL": "http://127.0.0.1:8080/v1",
                "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-s5",
                "LANGFUSE_HOST": "http://localhost:3000",
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
            },
            clear=True,
        ):
            self.assertFalse(fastapi_llm.is_configured())
            self.assertFalse(langfuse_tracer.config()["enabled"])

        # Trusted Cloud Run / Langfuse / allowlisted hosts over https are permitted
        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "TRUSTED_PROXY_HOSTS": "internal-llm.example,internal-langfuse.example",
                "STATELESS_LLM_PROXY_URL": "https://my-proxy-abc-uc.a.run.app/v1",
                "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-s5",
                "LANGFUSE_HOST": "https://cloud.langfuse.com",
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
                "TRUSTED_PROXY_HOSTS": "internal-llm.example,internal-langfuse.example",
                "STATELESS_LLM_PROXY_URL": "https://internal-llm.example/v1",
                "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-s5",
                "LANGFUSE_HOST": "https://internal-langfuse.example",
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
            },
            clear=True,
        ):
            self.assertTrue(fastapi_llm.is_configured())
            self.assertTrue(langfuse_tracer.config()["enabled"])

    # ---------------------------------------------------------------- S6

    def test_s6_key_separation_and_rotation_decrypt(self) -> None:
        # 1. Dedicated VAULT_ENCRYPTION_KEY is separate from SESSION_SECRET_KEY and SEARCH_SILO_API_TOKEN
        with patch.dict(
            os.environ,
            {
                "VAULT_ENCRYPTION_KEY": "dedicated-vault-master-key",
                "SESSION_SECRET_KEY": "distinct-session-signing-key",
                "SEARCH_SILO_API_TOKEN": "distinct-bearer-api-token",
            },
            clear=True,
        ):
            cipher = cloud_vault.encrypt_value({"api_key": "secret-1"})
            self.assertEqual(cloud_vault.decrypt_value(cipher), {"api_key": "secret-1"})
            state = cloud_vault._sign_state({"service": "google", "exp": 9999999999})
            self.assertEqual(cloud_vault._verify_state(state)["service"], "google")

        # SESSION_SECRET_KEY alone or SEARCH_SILO_API_TOKEN alone cannot decrypt VAULT_ENCRYPTION_KEY data
        with patch.dict(os.environ, {"SESSION_SECRET_KEY": "distinct-session-signing-key"}, clear=True):
            with self.assertRaises(Exception):
                cloud_vault.decrypt_value(cipher)
        with patch.dict(
            os.environ,
            {"SEARCH_SILO_API_TOKEN": "distinct-bearer-api-token", "SEARCH_SILO_ALLOW_DEV_VAULT": "1"},
            clear=True,
        ):
            with self.assertRaises(Exception):
                cloud_vault.decrypt_value(cipher)

        # 2. Rotation via VAULT_ENCRYPTION_KEY_PREV and VAULT_PREVIOUS_ENCRYPTION_KEYS
        with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "vault-key-v1"}, clear=True):
            v1_cipher = cloud_vault.encrypt_value("v1-secret")

        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "VAULT_ENCRYPTION_KEY": "vault-key-v2",
                "VAULT_ENCRYPTION_KEY_PREV": "vault-key-v1",
            },
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(v1_cipher), "v1-secret")
            v2_cipher = cloud_vault.encrypt_value("v2-secret")

        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "VAULT_ENCRYPTION_KEY": "vault-key-v2",
                "VAULT_PREVIOUS_ENCRYPTION_KEYS": "other-old-key, vault-key-v1",
            },
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(v1_cipher), "v1-secret")

        # New encryption used v2 (not v1)
        with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "vault-key-v2"}, clear=True):
            self.assertEqual(cloud_vault.decrypt_value(v2_cipher), "v2-secret")
        with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "vault-key-v1"}, clear=True):
            with self.assertRaises(Exception):
                cloud_vault.decrypt_value(v2_cipher)

        # 3. Backward-compatible rotation from legacy SESSION_SECRET_KEY and SEARCH_SILO_API_TOKEN
        with patch.dict(os.environ, {"SESSION_SECRET_KEY": "legacy-session-key"}, clear=True):
            sess_cipher = cloud_vault.encrypt_value("legacy-from-session")
        with patch.dict(
            os.environ,
            {"SEARCH_SILO_API_TOKEN": "legacy-api-token", "SEARCH_SILO_ALLOW_DEV_VAULT": "1"},
            clear=True,
        ):
            tok_cipher = cloud_vault.encrypt_value("legacy-from-token")

        with patch.dict(
            os.environ,
            {
                "K_SERVICE": "search-silo-api",
                "VAULT_ENCRYPTION_KEY": "vault-key-v2",
                "SESSION_SECRET_KEY": "legacy-session-key",
                "SEARCH_SILO_API_TOKEN": "legacy-api-token",
            },
            clear=True,
        ):
            self.assertEqual(cloud_vault.decrypt_value(sess_cipher), "legacy-from-session")
            self.assertEqual(cloud_vault.decrypt_value(tok_cipher), "legacy-from-token")

    def test_s6_fail_closed_in_strict_and_cloud_run_modes(self) -> None:
        fail_closed_envs = [
            {"K_SERVICE": "search-silo-api"},
            {"K_SERVICE": "search-silo-api", "SEARCH_SILO_API_TOKEN": "tok-only", "SESSION_SECRET_KEY": "sess-only"},
            {"SEARCH_SILO_STRICT_VAULT": "1"},
            {"SEARCH_SILO_STRICT_VAULT": "1", "SEARCH_SILO_API_TOKEN": "tok-only", "SESSION_SECRET_KEY": "sess-only"},
            {"SEARCH_SILO_ENV": "production", "SESSION_SECRET_KEY": "sess-only"},
            {"K_SERVICE": "search-silo-api", "VAULT_ENCRYPTION_KEY": "search-silo-dev-key"},
            {"SEARCH_SILO_STRICT_VAULT": "1", "VAULT_ENCRYPTION_KEY": "search-silo-dev-key"},
        ]
        for env in fail_closed_envs:
            with self.subTest(env=env):
                with patch.dict(os.environ, env, clear=True):
                    with self.assertRaises(RuntimeError):
                        cloud_vault.encrypt_value({"secret": "x"})
                    with self.assertRaises(RuntimeError):
                        cloud_vault.decrypt_value("fernet:abc")

    def test_s6_decrypt_errors_logged_and_surfaced(self) -> None:
        st = Store(self.db_path)
        try:
            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "alpha-key"}, clear=True):
                cloud_vault.put_secret(st, "keys", "SERPER_API_KEY", "serper-123")

            with patch.dict(os.environ, {"VAULT_ENCRYPTION_KEY": "beta-wrong-key"}, clear=True):
                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR) as cm:
                    val = cloud_vault.get_secret(st, "keys", "SERPER_API_KEY")
                self.assertIsNone(val)
                self.assertTrue(any("SERPER_API_KEY" in line for line in cm.output))
                self.assertTrue(
                    any(e["section"] == "keys" and e["name"] == "SERPER_API_KEY" for e in cloud_vault.last_decrypt_errors())
                )

                with self.assertRaises(Exception):
                    cloud_vault.get_secret(st, "keys", "SERPER_API_KEY", raise_on_error=True)

                with self.assertLogs("search_silo.cloud_vault", level=logging.ERROR):
                    self.assertEqual(cloud_vault.sync_cloud_credentials_to_env(st), [])

                with self.assertRaises(Exception):
                    cloud_vault.sync_cloud_credentials_to_env(st, strict=True)
        finally:
            st.close()

    # ---------------------------------------------------------------- S10

    def test_s10_no_redirect_opener_and_credentialed_clients_refuse_redirects(self) -> None:
        # Non-HTTP(S) schemes must be rejected by the shared helper
        with self.assertRaises(ValueError):
            http.no_redirect_urlopen("file:///etc/passwd")

        for code in (301, 302, 307, 308):
            with self.subTest(redirect_code=code), _RedirectCapturePair(status_code=code) as srv:
                # 1. Shared helper refuses redirect directly
                direct_req = urllib.request.Request(
                    f"{srv.redirect_url}/direct",
                    headers={"Authorization": "Bearer top-secret"},
                )
                with self.assertRaises(urllib.error.HTTPError) as direct_exc:
                    http.no_redirect_urlopen(direct_req, timeout=5.0)
                self.assertEqual(direct_exc.exception.code, code)

                # 2. fastapi_llm refuses redirect
                with patch.dict(
                    os.environ,
                    {
                        "STATELESS_LLM_PROXY_URL": f"{srv.redirect_url}/v1",
                        "STATELESS_LLM_PROXY_API_KEY": "proxy-secret-s10",
                    },
                    clear=True,
                ):
                    fastapi_llm._CACHE["models"] = []
                    with self.assertRaises(ProviderError) as m_exc:
                        fastapi_llm.list_frontier_models(force_refresh=True)
                    self.assertEqual(m_exc.exception.status, code)

                    with self.assertRaises(ProviderError) as c_exc:
                        fastapi_llm.chat_completion("claude-opus-5-5", "hello", timeout=5.0)
                    self.assertEqual(c_exc.exception.status, code)

                # 3. silo_mapper.trigger_langflow refuses redirect
                with patch.dict(
                    os.environ,
                    {"LANGFLOW_URL": srv.redirect_url, "LANGFLOW_API_KEY": "lf-secret-s10"},
                    clear=True,
                ):
                    with self.assertRaises(urllib.error.HTTPError) as lf_exc:
                        silo_mapper.trigger_langflow("flow-1", "hello", timeout=5.0)
                    self.assertEqual(lf_exc.exception.code, code)

                # 4. langfuse_tracer._post_batch refuses redirect
                ok = langfuse_tracer._post_batch(
                    srv.redirect_url,
                    "pk-lf-s10",
                    "sk-lf-s10",
                    [{"id": "1", "type": "trace-create"}],
                    timeout=5.0,
                )
                self.assertFalse(ok)

                # Redirect sink must NEVER receive any request or credential header
                self.assertEqual(srv.sink_requests, [])


if __name__ == "__main__":
    unittest.main()
