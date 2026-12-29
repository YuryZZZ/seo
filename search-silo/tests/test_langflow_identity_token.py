"""Offline tests for Cloud Run identity tokens on Langflow selfcheck and trigger calls."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from search_silo import auth, http, selfcheck, silo_mapper

KEYS = [
    "K_SERVICE", "CLOUD_RUN_JOB", "GCE_METADATA_HOST",
    "SEARCH_SILO_ENV", "LANGFLOW_URL", "LANGFLOW_API_KEY",
    "LANGFLOW_ALLOWED_HOSTS", "ALLOWED_EGRESS_HOSTS",
    "TRUSTED_LANGFLOW_HOSTS", "TRUSTED_PROXY_HOSTS",
    "ALLOWED_CREDENTIAL_HOSTS", "DEFAULT_LANGFLOW_FLOW_ID",
]
FAKE_JWT = "eyJhbGci.fake-payload.sig"
RUN_APP_URL = "https://langflow-v2-30591337479.us-central1.run.app"


def _mock_urlopen(body: bytes):
    m = mock.MagicMock()
    m.return_value.__enter__.return_value.read.return_value = body
    return m


class Fake:
    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({
            "method": method,
            "url": url,
            "headers": dict(headers or {}),
            "body": body,
            "timeout": timeout,
        })
        for key, (status, payload) in self.routes.items():
            if key in url:
                if isinstance(payload, (bytes, bytearray)):
                    return status, bytes(payload)
                return status, json.dumps(payload).encode("utf-8")
        return 404, b"{}"


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self._orig_transport, self._orig_sleep = http.TRANSPORT, http.SLEEP
        self.fake = Fake()
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._orig_transport, self._orig_sleep
        for k in KEYS:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v

    def run_langflow(self):
        return selfcheck.run_checks(only=["langflow"], include_paid=False)["results"]["langflow"]


class TestCloudRunOrigin(unittest.TestCase):
    def test_accepts_https_run_app_urls(self):
        cases = {
            RUN_APP_URL: RUN_APP_URL,
            f"{RUN_APP_URL}/health": RUN_APP_URL,
            "https://svc-abc-uc.a.run.app/": "https://svc-abc-uc.a.run.app",
            "HTTPS://Svc-ABC-uc.a.run.app.": "https://svc-abc-uc.a.run.app",
            "https://svc-abc-uc.a.run.app:443/x": "https://svc-abc-uc.a.run.app",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(auth.cloud_run_origin(url), expected)

    def test_rejects_non_run_app_or_unsafe_urls(self):
        for url in (
            "",
            None,
            "http://svc-abc-uc.a.run.app",
            "https://run.app",
            "https://a.run.app",
            "https://.run.app",
            "https://evil.example",
            "https://notrun.app",
            "https://run.app.evil.example",
            "https://user:pw@svc-abc-uc.a.run.app",
            "https://svc-abc-uc.a.run.app:8443",
        ):
            with self.subTest(url=url):
                self.assertIsNone(auth.cloud_run_origin(url))


class TestGoogleIdentityToken(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}

    def tearDown(self):
        for k in KEYS:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v

    def test_outside_gcp_runtime_returns_none_without_network(self):
        with mock.patch("urllib.request.urlopen") as m_open:
            self.assertIsNone(auth.google_identity_token(RUN_APP_URL))
        m_open.assert_not_called()

    def test_k_service_fetches_identity_token_from_metadata(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        with mock.patch("urllib.request.urlopen", _mock_urlopen(f"{FAKE_JWT}\n".encode("utf-8"))) as m_open:
            token = auth.google_identity_token(f"{RUN_APP_URL}/")
        self.assertEqual(token, FAKE_JWT)
        m_open.assert_called_once()
        req = m_open.call_args.args[0]
        self.assertIsInstance(req, urllib.request.Request)
        expected_url = (
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/"
            f"default/identity?audience={urllib.parse.quote(RUN_APP_URL, safe='')}&format=full"
        )
        self.assertEqual(req.full_url, expected_url)
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers.get("metadata-flavor"), "Google")
        self.assertEqual(m_open.call_args.kwargs.get("timeout"), 5)

    def test_cloud_run_job_also_allows_metadata_fetch(self):
        os.environ["CLOUD_RUN_JOB"] = "search-silo-jobs"
        with mock.patch("urllib.request.urlopen", _mock_urlopen(FAKE_JWT.encode("utf-8"))):
            self.assertEqual(auth.google_identity_token(RUN_APP_URL), FAKE_JWT)

    def test_gce_metadata_host_overrides_metadata_base(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["GCE_METADATA_HOST"] = "metadata.test:8080"
        with mock.patch("urllib.request.urlopen", _mock_urlopen(FAKE_JWT.encode("utf-8"))) as m_open:
            self.assertEqual(auth.google_identity_token(RUN_APP_URL), FAKE_JWT)
        req = m_open.call_args.args[0]
        self.assertTrue(
            req.full_url.startswith(
                "http://metadata.test:8080/computeMetadata/v1/instance/service-accounts/default/identity?"
            ),
            req.full_url,
        )

        os.environ["GCE_METADATA_HOST"] = "http://metadata.test:8080/"
        with mock.patch("urllib.request.urlopen", _mock_urlopen(FAKE_JWT.encode("utf-8"))) as m_open:
            self.assertEqual(auth.google_identity_token(RUN_APP_URL), FAKE_JWT)
        self.assertTrue(m_open.call_args.args[0].full_url.startswith("http://metadata.test:8080/computeMetadata/"))

    def test_metadata_errors_return_none_without_raising(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        failures = [
            OSError("metadata unreachable"),
            urllib.error.HTTPError("http://metadata", 403, "Forbidden", {}, None),
        ]
        for exc in failures:
            with self.subTest(exc=type(exc).__name__):
                with mock.patch("urllib.request.urlopen", side_effect=exc):
                    self.assertIsNone(auth.google_identity_token(RUN_APP_URL))

    def test_malformed_token_responses_return_none(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        for body in (b"", b"not-a-jwt", b"a.b", b"a.b.c.d", b"eyJ hbGci.sig.x", b"eyJhbGci.sig"):
            with self.subTest(body=body):
                with mock.patch("urllib.request.urlopen", _mock_urlopen(body)):
                    self.assertIsNone(auth.google_identity_token(RUN_APP_URL))

    def test_invalid_audience_returns_none_without_network(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        for aud in (
            "",
            "http://svc-abc-uc.a.run.app",
            "https://user:pw@svc-abc-uc.a.run.app",
            "https://svc-abc-uc.a.run.app?x=1",
            "https://svc-abc-uc.a.run.app#frag",
            "https:///path",
            "not a url",
        ):
            with self.subTest(aud=aud):
                with mock.patch("urllib.request.urlopen") as m_open:
                    self.assertIsNone(auth.google_identity_token(aud))
                m_open.assert_not_called()


class TestSelfcheckLangflowIdentity(Base):
    def test_run_app_url_sends_identity_token_and_api_key_on_cloud_run(self):
        secret = "lf-secret-token-999"
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["LANGFLOW_URL"] = RUN_APP_URL
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (200, {"status": "ok"})
        with mock.patch.object(auth, "google_identity_token", return_value=FAKE_JWT) as idt:
            res = self.run_langflow()
        idt.assert_called_once_with(RUN_APP_URL)
        self.assertEqual(res["status"], "pass", res)
        self.assertEqual(res["note"], "DEFAULT_LANGFLOW_FLOW_ID is unset")
        self.assertEqual(res["problems"], [])
        self.assertEqual(len(self.fake.calls), 1)
        call = self.fake.calls[0]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(call["url"], f"{RUN_APP_URL}/health")
        self.assertEqual(call["headers"].get("Authorization"), f"Bearer {FAKE_JWT}")
        self.assertEqual(call["headers"].get("x-api-key"), secret)
        dumped = json.dumps(res)
        self.assertNotIn(FAKE_JWT, dumped)
        self.assertNotIn(secret, dumped)

    def test_403_body_echoing_tokens_is_sanitised(self):
        secret = "lf-secret-token-999"
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["LANGFLOW_URL"] = RUN_APP_URL
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (
            403, {"detail": f"Forbidden: Bearer {FAKE_JWT} {secret}"}
        )
        with mock.patch.object(auth, "google_identity_token", return_value=FAKE_JWT):
            res = self.run_langflow()
        self.assertEqual(res["status"], "fail", res)
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(self.fake.calls[0]["headers"].get("Authorization"), f"Bearer {FAKE_JWT}")
        problem = res["problems"][0]
        self.assertTrue(problem.startswith("ProviderError: langflow HTTP 403"), problem)
        self.assertIn("roles/run/invoker", problem)
        self.assertIn("identity token", problem)
        self.assertIn("x-api-key", problem)
        self.assertNotIn("Forbidden:", problem)
        dumped = json.dumps(res)
        self.assertNotIn(FAKE_JWT, dumped)
        self.assertNotIn(secret, dumped)

    def test_run_app_metadata_failure_omits_authorization_header(self):
        secret = "lf-secret-token-999"
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["LANGFLOW_URL"] = RUN_APP_URL
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (200, {"status": "ok"})
        with mock.patch("urllib.request.urlopen", side_effect=OSError("no metadata")) as m_open:
            res = self.run_langflow()
        m_open.assert_called_once()
        self.assertEqual(res["status"], "pass", res)
        call = self.fake.calls[0]
        self.assertNotIn("Authorization", call["headers"])
        self.assertEqual(call["headers"].get("x-api-key"), secret)
        self.assertNotIn(secret, json.dumps(res))

    def test_non_run_app_host_gets_no_identity_token_even_on_cloud_run(self):
        secret = "lf-secret-token-999"
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["ALLOWED_EGRESS_HOSTS"] = "team.langflow.corp.example"
        os.environ["LANGFLOW_URL"] = "https://team.langflow.corp.example"
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["team.langflow.corp.example"] = (200, {"status": "ok"})
        with mock.patch.object(auth, "google_identity_token", return_value=FAKE_JWT) as idt:
            res = self.run_langflow()
        idt.assert_not_called()
        self.assertEqual(res["status"], "pass", res)
        call = self.fake.calls[0]
        self.assertNotIn("Authorization", call["headers"])
        self.assertEqual(call["headers"].get("x-api-key"), secret)

    def test_localhost_outside_runtime_gets_no_identity_token(self):
        secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "http://127.0.0.1:7860"
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["http://127.0.0.1:7860"] = (200, {"status": "ok"})
        with mock.patch("urllib.request.urlopen") as m_open:
            res = self.run_langflow()
        m_open.assert_not_called()
        self.assertEqual(res["status"], "pass", res)
        call = self.fake.calls[0]
        self.assertNotIn("Authorization", call["headers"])
        self.assertEqual(call["headers"].get("x-api-key"), secret)
        self.assertNotIn(secret, json.dumps(res))


class TestTriggerLangflowIdentity(Base):
    def test_run_app_url_attaches_identity_token_and_api_key(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        with mock.patch.object(auth, "google_identity_token", return_value=FAKE_JWT) as idt, \
                mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True}).encode("utf-8")
            res = silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=f"{RUN_APP_URL}/", api_key="lf-key")
        self.assertEqual(res, {"ok": True})
        idt.assert_called_once_with(RUN_APP_URL)
        req = m_open.call_args.args[0]
        self.assertIsInstance(req, urllib.request.Request)
        self.assertEqual(req.full_url, f"{RUN_APP_URL}/api/v1/run/flow-1")
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers.get("authorization"), f"Bearer {FAKE_JWT}")
        self.assertEqual(headers.get("x-api-key"), "lf-key")

    def test_non_run_app_host_gets_no_identity_token(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        os.environ["LANGFLOW_ALLOWED_HOSTS"] = "team.langflow.corp.example"
        with mock.patch.object(auth, "google_identity_token", return_value=FAKE_JWT) as idt, \
                mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True}).encode("utf-8")
            res = silo_mapper.trigger_langflow(
                "flow-1", "hi", langflow_url="https://team.langflow.corp.example", api_key="lf-key"
            )
        self.assertEqual(res, {"ok": True})
        idt.assert_not_called()
        headers = {k.lower(): v for k, v in m_open.call_args.args[0].header_items()}
        self.assertNotIn("authorization", headers)
        self.assertEqual(headers.get("x-api-key"), "lf-key")

    def test_metadata_failure_still_calls_without_authorization_header(self):
        os.environ["K_SERVICE"] = "search-silo-api"
        with mock.patch("urllib.request.urlopen", side_effect=OSError("no metadata")), \
                mock.patch.object(silo_mapper.http, "urlopen_no_redirect") as m_open:
            m_open.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True}).encode("utf-8")
            res = silo_mapper.trigger_langflow("flow-1", "hi", langflow_url=RUN_APP_URL, api_key="lf-key")
        self.assertEqual(res, {"ok": True})
        headers = {k.lower(): v for k, v in m_open.call_args.args[0].header_items()}
        self.assertNotIn("authorization", headers)
        self.assertEqual(headers.get("x-api-key"), "lf-key")


if __name__ == "__main__":
    unittest.main()
