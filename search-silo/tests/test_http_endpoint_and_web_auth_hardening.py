"""Unit tests for TASK-138: http endpoint URL validation / no_redirect_urlopen and web_auth hardening."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import time
import unittest
from unittest.mock import patch

from search_silo import http, web_auth


class TestHttpEndpointAndUrlopenHardening(unittest.TestCase):
    def test_validate_rejects_non_global_ips_even_when_public_https_or_allowlisted(self) -> None:
        non_global_cases = [
            ("https://100.64.0.1/v1", "100.64.0.1"),        # CGNAT (RFC 6598)
            ("https://198.18.0.1/v1", "198.18.0.1"),        # Benchmarking (RFC 2544)
            ("https://192.0.2.1/v1", "192.0.2.1"),          # TEST-NET-1 documentation
            ("https://[2001:db8::1]/v1", "2001:db8::1"),    # IPv6 documentation
        ]
        for url, host in non_global_cases:
            with self.subTest(url=url, mode="allow_any_public_https"):
                with self.assertRaises(ValueError):
                    http.validate_credential_endpoint_url(url, allow_any_public_https=True)
            with self.subTest(url=url, mode="allowed_hosts"):
                with self.assertRaises(ValueError):
                    http.validate_credential_endpoint_url(url, allowed_hosts={host})

    def test_validate_rejects_malformed_url_and_invalid_ports_without_echoing_secrets(self) -> None:
        bad_urls = [
            "https://[::1",
            "https://[::1:topsecret-token",
            "https://example.com:99999/v1",
            "https://example.com:abc/v1",
            "ftp://user:topsecret-token@example.com/v1",
            "not-a-url?api_key=topsecret-token",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                with self.assertRaises(ValueError) as ctx:
                    http.validate_credential_endpoint_url(bad, allow_any_public_https=True)
                msg = str(ctx.exception)
                self.assertNotIn("topsecret-token", msg)
                self.assertNotIn("[::1", msg)
                self.assertNotIn("99999", msg)

    def test_validate_preserves_loopback_allowance(self) -> None:
        for url in (
            "http://127.0.0.1:8080/v1",
            "http://[::1]:8080/v1",
            "http://localhost:8080/v1",
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    http.validate_credential_endpoint_url(url, allow_localhost_http=True),
                    url,
                )
                with self.assertRaises(ValueError):
                    http.validate_credential_endpoint_url(url, allow_localhost_http=False)

        self.assertEqual(
            http.validate_credential_endpoint_url(
                "https://127.0.0.1/v1",
                allowed_hosts={"127.0.0.1"},
                allow_localhost_http=False,
            ),
            "https://127.0.0.1/v1",
        )
        self.assertEqual(
            http.validate_credential_endpoint_url(
                "https://[::1]/v1",
                allowed_hosts={"::1"},
                allow_localhost_http=False,
            ),
            "https://[::1]/v1",
        )

    def test_validate_accepts_valid_public_ip_and_hostname(self) -> None:
        for url in (
            "https://8.8.8.8/v1",
            "https://[2606:4700:4700::1111]/v1",
            "https://api.example.com/v1",
            "https://api.example.com:8443/v1",
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    http.validate_credential_endpoint_url(url, allow_any_public_https=True),
                    url,
                )

        self.assertEqual(
            http.validate_credential_endpoint_url(
                "https://api.example.com/v1",
                allowed_hosts={"api.example.com"},
            ),
            "https://api.example.com/v1",
        )

    def test_no_redirect_urlopen_rejects_malformed_urls_and_invalid_ports(self) -> None:
        for bad in (
            "https://[::1",
            "https://[::1:secret-leak",
            "http://example.com:99999/v1",
            "https://example.com:abc/v1",
        ):
            with self.subTest(url=bad):
                with patch("urllib.request.urlopen") as mock_open:
                    with self.assertRaises(ValueError) as ctx:
                        http.no_redirect_urlopen(bad)
                    self.assertEqual(str(ctx.exception), "Malformed URL for outbound request.")
                    mock_open.assert_not_called()

        with self.assertRaises(ValueError):
            http.no_redirect_urlopen("file:///etc/passwd")


class TestWebAuthHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._env_patch = patch.dict(
            os.environ,
            {"SESSION_SECRET_KEY": "test-secret"},
            clear=True,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()

    def test_verify_rejects_non_ascii_body_or_signature(self) -> None:
        self.assertIsNone(web_auth._verify("bad\u00e9body.sig"))
        self.assertIsNone(web_auth._verify("validbody.bad\u00e9sig"))
        self.assertIsNone(web_auth._verify(""))
        self.assertIsNone(web_auth._verify(None))
        self.assertIsNone(web_auth._verify("nodot"))

    def test_verify_rejects_non_numeric_bool_nan_inf_or_expired_exp(self) -> None:
        bad_payloads = [
            {"exp": "soon"},
            {"exp": True},
            {"exp": False},
            {"exp": None},
            {},
            {"exp": int(time.time()) - 10},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                tok = web_auth._sign(payload)
                # Even if time.time() is 0.0, bool exp=True must still be rejected.
                if isinstance(payload.get("exp"), bool):
                    with patch.object(web_auth.time, "time", return_value=0.0):
                        self.assertIsNone(web_auth._verify(tok))
                else:
                    self.assertIsNone(web_auth._verify(tok))

        # _sign() itself must reject non-finite floats (allow_nan=False), and
        # _verify() must still reject hand-crafted HMAC-signed NaN/Inf tokens.
        for bad_float, raw_token in (
            (float("nan"), b'{"exp":NaN}'),
            (float("inf"), b'{"exp":Infinity}'),
            (float("-inf"), b'{"exp":-Infinity}'),
        ):
            with self.subTest(bad_float=bad_float):
                with self.assertRaises(ValueError):
                    web_auth._sign({"exp": bad_float})
                body = web_auth.base64.urlsafe_b64encode(raw_token).decode("ascii")
                sig = web_auth.hmac.new(web_auth._secret(), body.encode("ascii"), web_auth.hashlib.sha256).hexdigest()
                self.assertIsNone(web_auth._verify(f"{body}.{sig}"))

    def test_verify_accepts_valid_finite_future_exp(self) -> None:
        for exp in (int(time.time()) + 300, time.time() + 300.5):
            tok = web_auth._sign({"email": "ok@example.com", "exp": exp})
            res = web_auth._verify(tok)
            self.assertIsNotNone(res)
            self.assertEqual(res["email"], "ok@example.com")

    def test_read_session_rejects_non_string_or_empty_email(self) -> None:
        future = int(time.time()) + 3600
        bad_payloads = [
            {"email": 123, "exp": future},
            {"email": ["a@b.com"], "exp": future},
            {"email": {"addr": "a@b.com"}, "exp": future},
            {"email": None, "exp": future},
            {"email": "   ", "exp": future},
            {"nonce": "oauth-state-only", "exp": future},
        ]
        for allow_env in ({}, {"ALLOWED_GOOGLE_EMAILS": "owner@example.com"}):
            with patch.dict(os.environ, allow_env, clear=False):
                if not allow_env:
                    os.environ.pop("ALLOWED_GOOGLE_EMAILS", None)
                for payload in bad_payloads:
                    with self.subTest(allow_env=allow_env, payload=payload):
                        tok = web_auth._sign(payload)
                        self.assertIsNone(web_auth.read_session(tok))

    def test_read_session_accepts_valid_cookie_and_enforces_allowlist(self) -> None:
        cookie = web_auth.make_session_cookie("Owner@Example.com", "Owner")

        # Empty allowlist accepts valid signed session cookie
        os.environ.pop("ALLOWED_GOOGLE_EMAILS", None)
        sess = web_auth.read_session(cookie)
        self.assertIsNotNone(sess)
        self.assertEqual(sess["email"], "owner@example.com")

        # Matching allowlist accepts
        with patch.dict(os.environ, {"ALLOWED_GOOGLE_EMAILS": "owner@example.com"}, clear=False):
            sess2 = web_auth.read_session(cookie)
            self.assertIsNotNone(sess2)
            self.assertEqual(sess2["email"], "owner@example.com")

        # Non-matching allowlist rejects
        with patch.dict(os.environ, {"ALLOWED_GOOGLE_EMAILS": "other@example.com"}, clear=False):
            self.assertIsNone(web_auth.read_session(cookie))


if __name__ == "__main__":
    unittest.main()
