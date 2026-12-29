"""Regression tests for langfuse_logger host validation, no-redirects, and env aliases."""
from __future__ import annotations

import base64
import http.server as http_server
import io
import logging
import os
import threading
import unittest
import urllib.request
from unittest.mock import patch

from search_silo import http, langfuse_logger, langfuse_tracer

_ENV_KEYS = (
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "SEARCH_SILO_ENV",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST",
    "SEO_LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY",
    "SEO_LANGFUSE_SECRET_KEY",
    "ALLOWED_EGRESS_HOSTS",
    "TRUSTED_PROXY_HOSTS",
    "TRUSTED_LANGFUSE_HOSTS",
    "LANGFUSE_ALLOWED_HOSTS",
    "ALLOWED_CREDENTIAL_HOSTS",
)


class _FakeResponse:
    def __init__(self, status: int = 200) -> None:
        self.status = status

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class _RedirectHandler(http_server.BaseHTTPRequestHandler):
    seen_redirect: list[dict[str, str]] = []
    seen_sink: list[dict[str, str]] = []

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or "0")
        if length:
            self.rfile.read(length)
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        if self.path.startswith("/api/public/ingestion"):
            self.seen_redirect.append(hdrs)
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/sink")
            self.end_headers()
            return
        self.seen_sink.append(hdrs)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format, *args) -> None:  # noqa: A002
        return


class TestLangfuseLoggerHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.saved = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)
        langfuse_logger._ENSURED_DATASETS.clear()

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        langfuse_logger._ENSURED_DATASETS.clear()

    def test_untrusted_host_refused_without_network_or_credential_leak(self) -> None:
        pk = "pk-lf-test-secret-public"
        sk = "sk-lf-test-super-secret"
        os.environ["LANGFUSE_HOST"] = "https://evil.attacker.example"
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["LANGFUSE_SECRET_KEY"] = sk

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("search_silo.langfuse_logger")
        logger.addHandler(handler)
        try:
            with patch("search_silo.http.no_redirect_urlopen") as mock_open:
                ok = langfuse_logger._post("/api/public/ingestion", {"batch": []})
        finally:
            logger.removeHandler(handler)

        self.assertFalse(ok)
        mock_open.assert_not_called()
        output = stream.getvalue()
        self.assertNotIn(pk, output)
        self.assertNotIn(sk, output)
        self.assertNotIn(base64.b64encode(f"{pk}:{sk}".encode()).decode("ascii"), output)

    def test_untrusted_host_with_embedded_userinfo_does_not_leak_secret(self) -> None:
        secret = "embedded-super-secret-password"
        os.environ["LANGFUSE_HOST"] = f"https://user:{secret}@evil.attacker.example"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-test"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-test"

        with patch("search_silo.http.no_redirect_urlopen") as mock_open, \
                self.assertLogs("search_silo.langfuse_logger", level=logging.WARNING) as logs:
            ok = langfuse_logger._post("/api/public/ingestion", {"batch": []})

        self.assertFalse(ok)
        mock_open.assert_not_called()
        output = "\n".join(logs.output)
        self.assertNotIn(secret, output)
        self.assertNotIn("pk-lf-test", output)
        self.assertNotIn("sk-lf-test", output)

    def test_redirect_refused_and_auth_not_forwarded_to_sink(self) -> None:
        _RedirectHandler.seen_redirect.clear()
        _RedirectHandler.seen_sink.clear()
        server = http_server.HTTPServer(("127.0.0.1", 0), _RedirectHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            os.environ["LANGFUSE_HOST"] = f"http://127.0.0.1:{server.server_port}"
            os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-redirect"
            os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-redirect"
            no_proxy_opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), http._NoRedirectHandler
            )
            with patch.object(http, "_OPENER", no_proxy_opener):
                ok = langfuse_logger._post("/api/public/ingestion", {"batch": []})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertFalse(ok)
        self.assertEqual(len(_RedirectHandler.seen_redirect), 1)
        self.assertIn("authorization", _RedirectHandler.seen_redirect[0])
        self.assertEqual(_RedirectHandler.seen_sink, [])

    def test_trusted_host_success_sends_basic_auth_via_no_redirect(self) -> None:
        pk = "pk-lf-trusted"
        sk = "sk-lf-trusted"
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com/"
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["LANGFUSE_SECRET_KEY"] = sk

        captured: list[urllib.request.Request] = []

        def fake_open(req, timeout=None):
            captured.append(req)
            return _FakeResponse(200)

        with patch("search_silo.http.no_redirect_urlopen", side_effect=fake_open):
            ok = langfuse_logger._post("/api/public/ingestion", {"batch": []})

        self.assertTrue(ok)
        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.full_url, "https://cloud.langfuse.com/api/public/ingestion")
        self.assertEqual(req.get_method(), "POST")
        expected = "Basic " + base64.b64encode(f"{pk}:{sk}".encode()).decode("ascii")
        self.assertEqual(req.get_header("Authorization"), expected)

    def test_env_aliases_supported(self) -> None:
        os.environ["SEO_LANGFUSE_HOST"] = "https://lf.trusted.example/"
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = "pk-seo"
        os.environ["SEO_LANGFUSE_SECRET_KEY"] = "sk-seo"
        self.assertEqual(
            langfuse_logger._cfg(),
            ("https://lf.trusted.example", "pk-seo", "sk-seo"),
        )

        os.environ["LANGFUSE_BASE_URL"] = "https://base.trusted.example/"
        self.assertEqual(langfuse_logger._cfg()[0], "https://base.trusted.example")

        os.environ.pop("LANGFUSE_BASE_URL")
        os.environ.pop("SEO_LANGFUSE_HOST")
        os.environ["SEO_LANGFUSE_BASE_URL"] = "https://seo-base.trusted.example/"
        self.assertEqual(langfuse_logger._cfg()[0], "https://seo-base.trusted.example")

        os.environ["LANGFUSE_HOST"] = "   "
        os.environ["SEO_LANGFUSE_HOST"] = "https://primary.trusted.example"
        self.assertEqual(langfuse_logger._cfg()[0], "https://primary.trusted.example")

    def test_validation_uses_langfuse_tracer_allowlist(self) -> None:
        with patch.object(langfuse_tracer, "validate_langfuse_url", wraps=langfuse_tracer.validate_langfuse_url) as spy:
            os.environ["LANGFUSE_HOST"] = "https://evil.attacker.example"
            os.environ["LANGFUSE_PUBLIC_KEY"] = "pk"
            os.environ["LANGFUSE_SECRET_KEY"] = "sk"
            with patch("search_silo.http.no_redirect_urlopen") as mock_open:
                self.assertFalse(langfuse_logger._post("/api/public/ingestion", {}))
        spy.assert_called_once_with("https://evil.attacker.example")
        mock_open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
