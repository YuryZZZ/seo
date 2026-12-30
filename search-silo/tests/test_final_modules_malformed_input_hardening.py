"""Offline malformed-input hardening tests for auth.py, oauth.py, langfuse_logger.py, and cloud_vault.py (TASK-191)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import base64
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from search_silo import auth, cloud_vault, http, langfuse_logger, oauth
from search_silo.errors import ProviderError
from search_silo.store import Store
from search_silo.vault import Vault


class TestAuthMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.saved = {k: os.environ.pop(k, None) for k in ("K_SERVICE", "CLOUD_RUN_JOB", "GCE_METADATA_HOST")}

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_cloud_run_origin_rejects_bad_ports_malformed_ipv6_and_non_strings(self) -> None:
        for bad in (
            "https://svc.run.app:99999",
            "https://[::1",
            None,
            123,
            "",
            "https://run.app",
            "http://svc.run.app",
        ):
            self.assertIsNone(auth.cloud_run_origin(bad))  # type: ignore[arg-type]
        self.assertEqual(auth.cloud_run_origin("https://svc-abc.europe-west2.run.app/path"), "https://svc-abc.europe-west2.run.app")

    def test_google_identity_token_returns_none_on_malformed_ipv6_and_bad_port(self) -> None:
        os.environ["K_SERVICE"] = "test-service"
        with mock.patch("urllib.request.urlopen") as mocked_open:
            for bad in ("https://[::1", "https://svc.run.app:99999", None, 42, "http://svc.run.app"):
                self.assertIsNone(auth.google_identity_token(bad))  # type: ignore[arg-type]
            mocked_open.assert_not_called()


class TestOAuthMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.vault = Vault(self.tmp)
        self.orig_transport = http.TRANSPORT
        self.oauth = oauth.OAuth(self.vault, now=lambda: 1000.0)
        self.oauth.set_client("google", {"client_id": "abc.apps.googleusercontent.com", "client_secret": "sec"})

    def tearDown(self) -> None:
        http.TRANSPORT = self.orig_transport
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_google_client_rejects_non_string_cleanly(self) -> None:
        for bad in (None, 123, [], "{not json"):
            with self.assertRaises(ValueError):
                oauth.parse_google_client(bad)  # type: ignore[arg-type]

    def test_finish_guards_unhashable_state_and_malformed_token_lifetimes(self) -> None:
        # Unhashable state in query raises clean ValueError (not TypeError)
        with self.assertRaises(ValueError):
            self.oauth.finish("google", {"state": ["unhashable"], "code": "c"})  # type: ignore[dict-item]

        # Boolean refresh_token_expires_in must raise ProviderError (not succeed with 1s)
        url = self.oauth.start("google_search_console", "http://127.0.0.1:9999/cb")
        state = url.split("state=")[1].split("&")[0]
        payload = {
            "scope": auth.GSC_SCOPE,
            "refresh_token": "1//ref",
            "access_token": "ya29.acc",
            "refresh_token_expires_in": True,
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        with self.assertRaises(ProviderError):
            self.oauth.finish("google", {"state": state, "code": "abc"})

        # _remember falls back to 3600s when expires_in is bool/inf/bad
        for bad_exp in (True, float("inf"), float("nan"), -5, "bad"):
            acc = self.oauth._remember("google_search_console", {"access_token": "ya29.ok", "expires_in": bad_exp})
            self.assertEqual(acc, "ya29.ok")
            self.assertEqual(self.oauth._access["google_search_console"][1], 1000.0 + 3600 - 120)


class TestLangfuseLoggerMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.env_keys = ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
        self.saved = {k: os.environ.pop(k, None) for k in self.env_keys}

    def tearDown(self) -> None:
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_log_trace_and_score_skips_non_finite_bool_and_bad_scores(self) -> None:
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-test"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-test"
        posted: list[tuple[str, dict]] = []

        def fake_post(path: str, payload: dict, timeout: float = 6.0) -> bool:
            posted.append((path, payload))
            return True

        with mock.patch.object(langfuse_logger, "_post", side_effect=fake_post):
            for bad_score in (float("nan"), float("inf"), True, "not-a-float"):
                posted.clear()
                tid = langfuse_logger.log_trace_and_score("t", {}, score_name="s", score_value=bad_score)  # type: ignore[arg-type]
                self.assertIsNotNone(tid)
                self.assertEqual([p for p, _ in posted], ["/api/public/ingestion"])

            # Valid finite score posts both trace and score
            posted.clear()
            langfuse_logger.log_trace_and_score("t", {}, score_name="s", score_value=0.75)
            self.assertEqual([p for p, _ in posted], ["/api/public/ingestion", "/api/public/scores"])
            self.assertEqual(posted[1][1]["value"], 0.75)

            # record_exported_brief handles non-dict brief & non-list competitors cleanly
            ok = langfuse_logger.record_exported_brief(
                "example.com", "seo", "not-a-dict",  # type: ignore[arg-type]
                brief_path="/tmp/b.json", brief_sha256="a" * 64, gcs_uploaded=False,
            )
            self.assertTrue(ok)


class TestCloudVaultMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"), site_domain="example.com")
        self.env_keys = (
            "SESSION_SECRET_KEY",
            "VAULT_ENCRYPTION_KEY",
            "ALLOWED_EGRESS_HOSTS",
            "TRUSTED_PROXY_HOSTS",
            "OAUTH_BROKER_BASE_URL",
        )
        self.saved = {k: os.environ.pop(k, None) for k in self.env_keys}
        os.environ["SESSION_SECRET_KEY"] = "test-session-signing-secret-123456"
        os.environ["VAULT_ENCRYPTION_KEY"] = "test-vault-encryption-secret-123456"

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_parse_trusted_hosts_and_validate_url_handle_malformed_ipv6(self) -> None:
        hosts = cloud_vault.parse_trusted_proxy_hosts("https://[::1, trusted.example.run.app")
        self.assertIn("trusted.example.run.app", hosts)

        os.environ["TRUSTED_PROXY_HOSTS"] = "https://[::1, trusted.example.run.app"
        for bad in ("https://[::1", None, 123, ""):
            with self.assertRaises(ValueError):
                cloud_vault.validate_trusted_destination_url("LANGFUSE_HOST", bad)  # type: ignore[arg-type]

    def test_verify_state_guards_bad_exp_and_non_json_payload(self) -> None:
        for bad_exp in ("not-a-number", None, True):
            st = cloud_vault._sign_state({"service": "gsc", "exp": bad_exp})
            with self.assertRaises(ValueError):
                cloud_vault._verify_state(st)

        # _sign_state() rejects non-finite floats (allow_nan=False), and
        # _verify_state() also rejects hand-crafted HMAC-signed NaN state payloads.
        with self.assertRaises(ValueError):
            cloud_vault._sign_state({"service": "gsc", "exp": float("nan")})
        nan_body = base64.urlsafe_b64encode(b'{"service":"gsc","exp":NaN}').decode("ascii")
        nan_sig = cloud_vault.hmac.new(
            cloud_vault._signing_secret(), nan_body.encode("ascii"), cloud_vault.hashlib.sha256
        ).hexdigest()
        with self.assertRaises(ValueError):
            cloud_vault._verify_state(f"{nan_body}.{nan_sig}")

        # Valid HMAC over non-JSON bytes raises clean ValueError (not JSONDecodeError/binascii)
        bad_body = base64.urlsafe_b64encode(b"\xff\xfe").decode("ascii")
        sig = cloud_vault.hmac.new(cloud_vault._signing_secret(), bad_body.encode("ascii"), cloud_vault.hashlib.sha256).hexdigest()
        with self.assertRaises(ValueError):
            cloud_vault._verify_state(f"{bad_body}.{sig}")

    def test_finish_broker_oauth_guards_malformed_payload_and_expires_at(self) -> None:
        for bad_payload in (None, "", "!!!not-base64!!!", base64.urlsafe_b64encode(b"[1,2,3]").decode("ascii")):
            with self.assertRaises(ValueError):
                cloud_vault.finish_broker_oauth(self.store, "gsc", bad_payload)  # type: ignore[arg-type]

        # Non-string access_token rejected cleanly
        bad_tok = base64.urlsafe_b64encode(json.dumps({"access_token": 12345}).encode()).decode("ascii")
        with self.assertRaises(ValueError):
            cloud_vault.finish_broker_oauth(self.store, "gsc", bad_tok)


if __name__ == "__main__":
    unittest.main()
