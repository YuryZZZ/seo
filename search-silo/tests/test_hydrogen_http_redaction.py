"""Regression tests for http.redact() and ProviderError secret scrubbing."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import unittest

from search_silo import http
from search_silo.errors import ProviderError


class TestHttpSecretRedaction(unittest.TestCase):
    def setUp(self):
        self.orig_transport = http.TRANSPORT
        self.orig_sleep = http.SLEEP
        http.SLEEP = lambda s: None

    def tearDown(self):
        http.TRANSPORT = self.orig_transport
        http.SLEEP = self.orig_sleep

    def test_redacts_basic_auth_headers(self):
        raw = "Authorization: Basic dXNlcjpzZWNyZXRwYXNzd29yZA== and basic YWJjZGVmZ2g+/w=="
        out = http.redact(raw)
        self.assertNotIn("dXNlcjpzZWNyZXRwYXNzd29yZA==", out)
        self.assertNotIn("YWJjZGVmZ2g+/w==", out)
        self.assertIn("Basic ***", out)
        self.assertIn("basic ***", out)
        prose = "Basic authentication required; BASIC USAGE ONLY"
        self.assertEqual(http.redact(prose), prose)

    def test_redacts_google_aiza_and_perplexity_pplx_keys(self):
        g_key = "AIzaSyDummyKeyValue1234567890_abcd-EF"
        p_key = "pplx-1234567890abcdef_GHIJ"
        out = http.redact(f"Rejected {g_key} and {p_key}; query=seo")
        self.assertNotIn(g_key, out)
        self.assertNotIn(p_key, out)
        self.assertIn("AIza***", out)
        self.assertIn("pplx-***", out)
        self.assertIn("query=seo", out)

    def test_redacts_json_secret_fields_without_corrupting_safe_fields(self):
        payload = json.dumps({
            "api_key": "sec_api_key_1",
            "apikey": "sec_apikey_2",
            "x-api-key": "sec_x_api_3",
            "token": "sec_tok_4",
            "access_token": "sec_acc_5",
            "secret": "sec_val_6",
            "client_secret": "sec_cli_7",
            "password": "sec_pw_8",
            "empty_token": "",
            "prompt_tokens": "120",
            "status": "unauthorized",
        })
        out = http.redact(payload)
        for secret in (
            "sec_api_key_1", "sec_apikey_2", "sec_x_api_3",
            "sec_tok_4", "sec_acc_5", "sec_val_6", "sec_cli_7", "sec_pw_8",
        ):
            self.assertNotIn(secret, out)
        self.assertIn('"api_key": "***"', out)
        self.assertIn('"apikey": "***"', out)
        self.assertIn('"x-api-key": "***"', out)
        self.assertIn('"token": "***"', out)
        self.assertIn('"access_token": "***"', out)
        self.assertIn('"secret": "***"', out)
        self.assertIn('"client_secret": "***"', out)
        self.assertIn('"password": "***"', out)
        self.assertIn('"empty_token": ""', out)
        self.assertIn('"prompt_tokens": "120"', out)
        self.assertIn('"status": "unauthorized"', out)

    def test_preserves_existing_patterns_and_handles_empty(self):
        self.assertEqual(http.redact(""), "")
        raw = "GET https://x.example/a?api_key=SECRET123&q=1 Bearer abcdefghijklmnop sk-proj-abcdefgh12345678"
        out = http.redact(raw)
        for secret in ("SECRET123", "abcdefghijklmnop", "abcdefgh12345678"):
            self.assertNotIn(secret, out)
        self.assertIn("q=1", out)
        self.assertIn("Bearer ***", out)
        self.assertIn("sk-***", out)

    def test_request_json_redacts_new_secret_forms_in_http_error_and_exception(self):
        p_key = "pplx-abcdefghijklmnop1234"
        g_key = "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz12"
        body = json.dumps({"error": f"bad Basic ZHVtbXk6c2VjcmV0 {g_key}", "api_key": "jsonsecret999"})
        http.TRANSPORT = lambda m, u, h, b, t: (401, body.encode())
        with self.assertRaises(ProviderError) as ctx:
            http.request_json("prov", "POST", "https://api.example/v1")
        msg = str(ctx.exception)
        self.assertNotIn("ZHVtbXk6c2VjcmV0", msg)
        self.assertNotIn(g_key, msg)
        self.assertNotIn("jsonsecret999", msg)

        def boom(m, u, h, b, t):
            raise RuntimeError(f"failed with {p_key} and Basic c2VjcmV0OnBhc3N3b3Jk")

        http.TRANSPORT = boom
        with self.assertRaises(ProviderError) as ctx2:
            http.request_json("prov", "GET", "https://api.example/v1")
        msg2 = str(ctx2.exception)
        self.assertNotIn(p_key, msg2)
        self.assertNotIn("c2VjcmV0OnBhc3N3b3Jk", msg2)


if __name__ == "__main__":
    unittest.main()
