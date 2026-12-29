"""Offline tests for langfuse_tracer aliases and selfcheck Langfuse/Langflow probes."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import base64
import json
import os
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from search_silo import http, langfuse_tracer, selfcheck
from search_silo.providers import gsc as gsc_mod

KEYS = [
    "SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
    "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY", "PERPLEXITY_API_KEY",
    "OPENAI_API_KEY", "GEMINI_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID", "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "GOOGLE_ADS_API_VERSION", "PERPLEXITY_MODEL", "OPENAI_SEARCH_MODEL", "GEMINI_SEARCH_MODEL",
    "STATELESS_LLM_PROXY_API_KEY", "STATELESS_LLM_PROXY_URL",
    "LANGFLOW_URL", "LANGFLOW_API_KEY", "LANGFLOW_ALLOWED_HOSTS", "DEFAULT_LANGFLOW_FLOW_ID",
    "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY",
    "ALLOWED_EGRESS_HOSTS", "TRUSTED_PROXY_HOSTS", "TRUSTED_LANGFUSE_HOSTS",
    "LANGFUSE_ALLOWED_HOSTS", "ALLOWED_CREDENTIAL_HOSTS",
    "K_SERVICE", "CLOUD_RUN_JOB", "GCE_METADATA_HOST", "SEARCH_SILO_ENV",
]

LANGFUSE_KEYS = [
    "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY",
]


class Fake:
    """Routes by URL substring; records full request details."""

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


class _RedirectHandler(BaseHTTPRequestHandler):
    hits = {}

    def _record(self):
        cls = type(self)
        cls.hits[self.path] = cls.hits.get(self.path, 0) + 1

    def do_GET(self):
        self._record()
        if self.path == "/api/public/projects":
            self.send_response(302)
            self.send_header("Location", "/sink")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/sink":
            body = json.dumps({"data": [{"id": "proj_1", "name": "sink"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_POST(self):
        self._record()
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if self.path == "/api/public/ingestion":
            self.send_response(302)
            self.send_header("Location", "/sink")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/sink":
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._orig_transport, self._orig_sleep = http.TRANSPORT, http.SLEEP
        self._orig_opener = http._OPENER
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None
        self._tok = gsc_mod.google_access_token
        gsc_mod.google_access_token = lambda scopes: "tok"

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._orig_transport, self._orig_sleep
        http._OPENER = self._orig_opener
        gsc_mod.google_access_token = self._tok
        for k in KEYS:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v

    def run_only(self, *names, include_paid=False):
        return selfcheck.run_checks(only=list(names), include_paid=include_paid)["results"]


class TestLangfuseSelfcheck(Base):
    def test_unconfigured_langfuse_skips_without_http(self):
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "skipped", res)
        self.assertEqual(res["reason"], "not configured")
        self.assertEqual(res["cost"], "free")
        self.assertEqual(
            res["missing"],
            ["LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"],
        )
        self.assertEqual(self.fake.calls, [])

    def test_partial_langfuse_config_skips_without_http(self):
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = "pk-lf-partial-123456"
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "skipped", res)
        self.assertEqual(res["reason"], "not configured")
        self.assertEqual(res["missing"], ["LANGFUSE_SECRET_KEY"])
        self.assertEqual(self.fake.calls, [])

    def test_configured_langfuse_passes_free_with_basic_auth_and_redaction(self):
        pk = "pk-lf-1234567890"
        sk = "sk-lf-0987654321"
        expected_token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com/"
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["LANGFUSE_SECRET_KEY"] = sk
        self.fake.routes["cloud.langfuse.com/api/public/projects"] = (
            200, {"data": [{"id": "proj_1", "name": "Search Silo"}]}
        )
        res = self.run_only("langfuse", include_paid=False)["langfuse"]
        self.assertEqual(res["status"], "pass", res)
        self.assertEqual(res["cost"], "free")
        self.assertEqual(res["problems"], [])
        self.assertEqual(len(self.fake.calls), 1)
        call = self.fake.calls[0]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(call["url"], "https://cloud.langfuse.com/api/public/projects")
        self.assertEqual(call["headers"]["Authorization"], f"Basic {expected_token}")
        dumped = json.dumps(res)
        self.assertNotIn(pk, dumped)
        self.assertNotIn(sk, dumped)
        self.assertNotIn(expected_token, dumped)

    def test_seo_alias_env_vars_configure_langfuse_probe(self):
        pk = "pk-lf-alias-123456"
        sk = "sk-lf-alias-654321"
        expected_token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
        os.environ["SEO_LANGFUSE_BASE_URL"] = "https://eu.cloud.langfuse.com/"
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["SEO_LANGFUSE_SECRET_KEY"] = sk
        self.fake.routes["eu.cloud.langfuse.com/api/public/projects"] = (
            200, {"data": [{"id": "proj_eu"}]}
        )
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "pass", res)
        call = self.fake.calls[0]
        self.assertEqual(call["url"], "https://eu.cloud.langfuse.com/api/public/projects")
        self.assertEqual(call["headers"]["Authorization"], f"Basic {expected_token}")
        dumped = json.dumps(res)
        for secret in (pk, sk, expected_token):
            self.assertNotIn(secret, dumped)

    def test_empty_projects_list_warns(self):
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-empty-123456"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-empty-654321"
        self.fake.routes["cloud.langfuse.com/api/public/projects"] = (200, {"data": []})
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "warn", res)
        self.assertIn("no Langfuse projects", res["note"])
        self.assertEqual(res["problems"], [])

    def test_bad_shape_and_non_mapping_project_fail(self):
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-shape-123456"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-shape-654321"
        self.fake.routes["cloud.langfuse.com/api/public/projects"] = (200, {"projects": []})
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "fail", res)
        self.assertTrue(any("data" in p for p in res["problems"]), res["problems"])

        self.fake.routes["cloud.langfuse.com/api/public/projects"] = (200, {"data": [["bad"]]})
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "fail", res)
        self.assertIn("project 0: not a mapping", res["problems"])

    def test_untrusted_host_is_refused_without_http_or_secret_leak(self):
        pk = "pk-lf-untrusted-123456"
        sk = "sk-lf-untrusted-654321"
        for bad_host in (
            "https://evil.attacker.example",
            "http://cloud.langfuse.com",
            "https://run.app",
        ):
            os.environ["LANGFUSE_HOST"] = bad_host
            os.environ["LANGFUSE_PUBLIC_KEY"] = pk
            os.environ["LANGFUSE_SECRET_KEY"] = sk
            res = self.run_only("langfuse")["langfuse"]
            self.assertEqual(res["status"], "fail", (bad_host, res))
            self.assertTrue(
                any("Invalid or untrusted Langfuse host" in p for p in res["problems"]),
                (bad_host, res["problems"]),
            )
            self.assertEqual(self.fake.calls, [], bad_host)
            dumped = json.dumps(res)
            self.assertNotIn(pk, dumped)
            self.assertNotIn(sk, dumped)

    def test_userinfo_in_host_is_refused_without_leaking_password(self):
        password = "supersecretpw999"
        os.environ["LANGFUSE_HOST"] = f"https://user:{password}@cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-userinfo-123456"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-userinfo-654321"
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "fail", res)
        self.assertTrue(
            any("Invalid or untrusted Langfuse host" in p for p in res["problems"]),
            res["problems"],
        )
        self.assertEqual(self.fake.calls, [])
        self.assertNotIn(password, json.dumps(res))

    def test_fake_302_redirect_is_refused_once_without_forwarding_secret(self):
        pk = "pk-lf-redir-123456"
        sk = "sk-lf-redir-654321"
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["LANGFUSE_SECRET_KEY"] = sk
        self.fake.routes["cloud.langfuse.com"] = (
            302, {"location": "https://evil.example/steal", "detail": f"{pk} {sk}"}
        )
        res = self.run_only("langfuse")["langfuse"]
        self.assertEqual(res["status"], "fail", res)
        self.assertEqual(len(self.fake.calls), 1)
        self.assertIn("redirect refused", res["problems"][0])
        dumped = json.dumps(res)
        self.assertNotIn(pk, dumped)
        self.assertNotIn(sk, dumped)
        self.assertNotIn("evil.example/steal", dumped)

    def test_401_403_500_errors_redact_credentials_and_bodies(self):
        pk = "pk-lf-err-123456"
        sk = "sk-lf-err-654321"
        token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
        os.environ["LANGFUSE_HOST"] = "https://cloud.langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
        os.environ["LANGFUSE_SECRET_KEY"] = sk
        for status, expected_fragment in ((401, "authentication failed"), (403, "authentication failed"), (500, "request failed")):
            self.fake.calls = []
            self.fake.routes["cloud.langfuse.com"] = (
                status, {"error": f"bad {pk} {sk} Basic {token}"}
            )
            res = self.run_only("langfuse")["langfuse"]
            self.assertEqual(res["status"], "fail", (status, res))
            self.assertTrue(
                res["problems"][0].startswith(f"ProviderError: langfuse HTTP {status}"),
                (status, res["problems"]),
            )
            self.assertIn(expected_fragment, res["problems"][0])
            dumped = json.dumps(res)
            for secret in (pk, sk, token):
                self.assertNotIn(secret, dumped)
            expected_calls = 3 if status == 500 else 1
            self.assertEqual(len(self.fake.calls), expected_calls, status)

    def test_real_local_loopback_302_is_refused_and_sink_not_visited(self):
        _RedirectHandler.hits = {}
        server = ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            pk = "pk-lf-loop-123456"
            sk = "sk-lf-loop-654321"
            os.environ["LANGFUSE_HOST"] = f"http://127.0.0.1:{port}"
            os.environ["LANGFUSE_PUBLIC_KEY"] = pk
            os.environ["LANGFUSE_SECRET_KEY"] = sk
            http.TRANSPORT = self._orig_transport
            no_redirect_opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), http._NoRedirectHandler
            )
            with mock.patch.object(http, "_OPENER", no_redirect_opener):
                res = self.run_only("langfuse")["langfuse"]
            self.assertEqual(res["status"], "fail", res)
            self.assertTrue(
                any("redirect refused" in p for p in res["problems"]), res["problems"]
            )
            self.assertEqual(_RedirectHandler.hits.get("/api/public/projects"), 1)
            self.assertNotIn("/sink", _RedirectHandler.hits)
            dumped = json.dumps(res)
            self.assertNotIn(pk, dumped)
            self.assertNotIn(sk, dumped)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


class TestLangfuseTracerAliases(Base):
    def test_read_config_and_config_support_seo_aliases(self):
        os.environ["SEO_LANGFUSE_HOST"] = "https://us.cloud.langfuse.com/"
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = "pk-lf-seo-123456"
        os.environ["SEO_LANGFUSE_SECRET_KEY"] = "sk-lf-seo-654321"
        host, pub, sec = langfuse_tracer._read_config()
        self.assertEqual(host, "https://us.cloud.langfuse.com")
        self.assertEqual(pub, "pk-lf-seo-123456")
        self.assertEqual(sec, "sk-lf-seo-654321")
        cfg = langfuse_tracer.config()
        self.assertTrue(cfg["enabled"], cfg)
        self.assertEqual(cfg["host"], "https://us.cloud.langfuse.com")

    def test_alias_precedence_and_whitespace_fallback(self):
        os.environ["LANGFUSE_HOST"] = "   "
        os.environ["LANGFUSE_BASE_URL"] = "https://us.cloud.langfuse.com/"
        os.environ["SEO_LANGFUSE_HOST"] = "https://eu.cloud.langfuse.com/"
        os.environ["SEO_LANGFUSE_BASE_URL"] = "https://langfuse.com"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-primary-123456"
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = "pk-alias-654321"
        os.environ["SEO_LANGFUSE_SECRET_KEY"] = "sk-alias-999999"
        host, pub, sec = langfuse_tracer._read_config()
        self.assertEqual(host, "https://us.cloud.langfuse.com")
        self.assertEqual(pub, "pk-primary-123456")
        self.assertEqual(sec, "sk-alias-999999")

        os.environ["LANGFUSE_BASE_URL"] = ""
        host, _, _ = langfuse_tracer._read_config()
        self.assertEqual(host, "https://eu.cloud.langfuse.com")
        os.environ["SEO_LANGFUSE_HOST"] = ""
        host, _, _ = langfuse_tracer._read_config()
        self.assertEqual(host, "https://langfuse.com")

    def test_record_trace_uses_seo_aliases_and_posts_to_ingestion(self):
        host = "https://us.cloud.langfuse.com/"
        pub = "pk-lf-record-123456"
        sec = "sk-lf-record-654321"
        os.environ["SEO_LANGFUSE_HOST"] = host
        os.environ["SEO_LANGFUSE_PUBLIC_KEY"] = pub
        os.environ["SEO_LANGFUSE_SECRET_KEY"] = sec
        with mock.patch.object(langfuse_tracer, "_post_batch", return_value=True) as post:
            trace_id = langfuse_tracer.record_trace(
                "selfcheck-probe", input_data={"q": "x"}, output_data={"ok": True}, async_send=False
            )
        self.assertIsNotNone(trace_id)
        self.assertEqual(post.call_count, 1)
        args = post.call_args[0]
        self.assertEqual(args[0], "https://us.cloud.langfuse.com")
        self.assertEqual(args[1], pub)
        self.assertEqual(args[2], sec)
        self.assertEqual(args[3][0]["type"], "trace-create")

    def test_untrusted_host_rejected_by_config_record_trace_and_post_batch(self):
        os.environ["LANGFUSE_HOST"] = "https://evil.attacker.example"
        os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-bad-123456"
        os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-bad-654321"
        cfg = langfuse_tracer.config()
        self.assertFalse(cfg["enabled"])
        self.assertIsNone(cfg["host"])
        with mock.patch.object(langfuse_tracer, "_post_batch", return_value=True) as post:
            self.assertIsNone(langfuse_tracer.record_trace("blocked", async_send=False))
            post.assert_not_called()
        with mock.patch.object(langfuse_tracer, "_open_no_redirect") as opener:
            self.assertFalse(langfuse_tracer._post_batch(
                "https://evil.attacker.example", "pk-lf-bad-123456", "sk-lf-bad-654321", []
            ))
            opener.assert_not_called()

    def test_untrusted_host_warning_does_not_log_userinfo_secret(self):
        password = "topsecretpw999"
        os.environ["LANGFUSE_HOST"] = f"https://user:{password}@evil.attacker.example"
        with self.assertLogs("search_silo.langfuse_tracer", level="WARNING") as cm:
            cfg = langfuse_tracer.config()
        self.assertFalse(cfg["enabled"])
        joined = "\n".join(cm.output)
        self.assertNotIn(password, joined)

    def test_post_batch_redirect_is_refused_and_returns_false(self):
        _RedirectHandler.hits = {}
        server = ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            no_redirect_opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), http._NoRedirectHandler
            )
            with mock.patch.object(http, "_OPENER", no_redirect_opener):
                ok = langfuse_tracer._post_batch(
                    f"http://127.0.0.1:{port}", "pk-lf-post-123456", "sk-lf-post-654321",
                    [{"type": "trace-create", "body": {"id": "t1"}}], timeout=2.0,
                )
            self.assertFalse(ok)
            self.assertEqual(_RedirectHandler.hits.get("/api/public/ingestion"), 1)
            self.assertNotIn("/sink", _RedirectHandler.hits)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


class TestLangflowSelfcheck(Base):
    def test_langflow_403_explains_cloud_run_iam_invoker_auth_and_redacts(self):
        secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "https://langflow-v2-30591337479.us-central1.run.app"
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (
            403, {"detail": f"Forbidden: {secret}"}
        )
        res = self.run_only("langflow")["langflow"]
        self.assertEqual(res["status"], "fail", res)
        self.assertEqual(len(self.fake.calls), 1)
        problem = res["problems"][0]
        self.assertTrue(problem.startswith("ProviderError: langflow HTTP 403"), problem)
        self.assertIn("roles/run/invoker", problem)
        self.assertIn("identity token", problem)
        self.assertIn("x-api-key", problem)
        self.assertEqual(self.fake.calls[0]["headers"].get("x-api-key"), secret)
        self.assertNotIn(secret, json.dumps(res))

    def test_langflow_non_403_error_does_not_claim_iam_and_redacts(self):
        secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "https://langflow-v2-30591337479.us-central1.run.app"
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (
            401, {"detail": f"Unauthorized: {secret}"}
        )
        res = self.run_only("langflow")["langflow"]
        self.assertEqual(res["status"], "fail", res)
        problem = res["problems"][0]
        self.assertTrue(problem.startswith("ProviderError: langflow HTTP 401"), problem)
        self.assertNotIn("roles/run/invoker", problem)
        self.assertNotIn(secret, json.dumps(res))

    def test_langflow_healthy_passes_with_unset_flow_id_note(self):
        secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "https://langflow-v2-30591337479.us-central1.run.app"
        os.environ["LANGFLOW_API_KEY"] = secret
        self.fake.routes["langflow-v2-30591337479.us-central1.run.app"] = (200, {"status": "ok"})
        res = self.run_only("langflow")["langflow"]
        self.assertEqual(res["status"], "pass", res)
        self.assertEqual(res["note"], "DEFAULT_LANGFLOW_FLOW_ID is unset")
        self.assertEqual(self.fake.calls[0]["headers"].get("x-api-key"), secret)
        self.assertNotIn(secret, json.dumps(res))

    def test_langflow_untrusted_host_is_refused_without_http(self):
        secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "https://evil.attacker.example"
        os.environ["LANGFLOW_API_KEY"] = secret
        res = self.run_only("langflow")["langflow"]
        self.assertEqual(res["status"], "fail", res)
        self.assertEqual(self.fake.calls, [])
        self.assertNotIn(secret, json.dumps(res))


if __name__ == "__main__":
    unittest.main()
