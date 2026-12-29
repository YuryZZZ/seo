"""Offline tests for search_silo.selfcheck. All HTTP is faked; nothing touches the network."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from search_silo import http, selfcheck
from search_silo.errors import ProviderError
from search_silo.providers import gsc as gsc_mod
from search_silo.providers.serp import Serper

KEYS = ["SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
        "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY", "PERPLEXITY_API_KEY",
        "OPENAI_API_KEY", "GEMINI_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD",
        "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID", "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
        "GOOGLE_ADS_API_VERSION", "PERPLEXITY_MODEL", "OPENAI_SEARCH_MODEL", "GEMINI_SEARCH_MODEL",
        "STATELESS_LLM_PROXY_API_KEY", "STATELESS_LLM_PROXY_URL", "LANGFLOW_URL", "LANGFLOW_API_KEY",
        "DEFAULT_LANGFLOW_FLOW_ID",
        "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL",
        "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY"]

KEYED = ["brave", "serper", "serpapi", "features", "psi", "crux", "kg", "opr", "bing", "indexnow",
         "perplexity", "openai", "gemini", "ads_keywords", "dfs_keywords", "backlinks",
         "fastapi_llm", "langflow", "langfuse"]

DDG_OK = {"Heading": "Python (programming language)", "AbstractText": "Python is a programming language.",
          "RelatedTopics": [{"Text": "Monty Python"}]}


class Fake:
    """Routes by URL substring. Unrouted URLs get a 404, so a missing route shows up as a failure."""

    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url})
        for key, resp in self.routes.items():
            if key in url:
                status, payload = resp
                return status, json.dumps(payload).encode()
        return 404, b"{}"

    def hosts_called(self):
        return {c["url"].split("/")[2] for c in self.calls}


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None
        self._tok = gsc_mod.google_access_token
        gsc_mod.google_access_token = lambda scopes: "tok"
        self.fake.routes["api.duckduckgo.com"] = (200, DDG_OK)
        self.fake.routes["searchconsole.googleapis.com"] = (200, {"siteEntry": []})

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        gsc_mod.google_access_token = self._tok
        for k in KEYS:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v

    def run_only(self, *names, include_paid=True):
        return selfcheck.run_checks(only=list(names), include_paid=include_paid)["results"]


SERPER_OK = {"organic": [{"position": 1, "title": "Weather", "link": "https://weather.example/",
                          "snippet": "Forecast"}, {"position": 2, "title": "More",
                                                   "link": "https://news.example/", "snippet": "x"}]}


class TestNothingConfigured(Base):
    def test_keyed_providers_are_skipped_never_passed(self):
        report = selfcheck.run_checks()
        results = report["results"]
        for name in KEYED:
            self.assertEqual(results[name]["status"], "skipped", name)
            self.assertNotEqual(results[name]["status"], "pass")
        self.assertEqual(results["serper"]["reason"], "not configured")

    def test_only_keyless_checks_make_calls(self):
        selfcheck.run_checks()
        self.assertTrue(self.fake.calls)
        self.assertTrue(self.fake.hosts_called() <= {"api.duckduckgo.com", "searchconsole.googleapis.com"},
                        self.fake.hosts_called())

    def test_keyless_checks_run(self):
        results = selfcheck.run_checks()["results"]
        self.assertIn(results["ddg"]["status"], {"pass", "warn"})
        self.assertIn(results["gsc"]["status"], {"pass", "warn"})


class TestSerp(Base):
    def test_correct_serper_response_passes(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        self.fake.routes["google.serper.dev"] = (200, SERPER_OK)
        res = self.run_only("serper")["serper"]
        self.assertEqual(res["status"], "pass", res)
        self.assertEqual(res["cost"], "paid")
        self.assertEqual(res["problems"], [])

    def test_items_without_urls_fail_and_name_the_url(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [{"position": 1, "title": "no link"}]})
        res = self.run_only("serper")["serper"]
        self.assertEqual(res["status"], "fail")
        self.assertTrue(any("url" in p for p in res["problems"]), res["problems"])

    def test_http_401_fails_and_hides_the_key(self):
        secret = "SERPER-TEST-KEY-12345"
        os.environ["SERPER_API_KEY"] = secret
        self.fake.routes["google.serper.dev"] = (401, {"message": f"bad key api_key={secret}"})
        res = self.run_only("serper")["serper"]
        self.assertEqual(res["status"], "fail")
        self.assertTrue(res["problems"][0].startswith("ProviderError: serper HTTP 401"), res["problems"])
        self.assertNotIn(secret, json.dumps(res))

    def test_unexpected_exception_is_a_fail_not_a_crash(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        with mock.patch.object(Serper, "search", side_effect=RuntimeError("boom")):
            res = self.run_only("serper")["serper"]
        self.assertEqual(res["status"], "fail")
        self.assertEqual(res["problems"], ["RuntimeError: boom"])

    def test_one_provider_raising_does_not_stop_the_rest(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        self.fake.routes["google.serper.dev"] = (200, SERPER_OK)
        with mock.patch.object(Serper, "search", side_effect=RuntimeError("boom")):
            results = selfcheck.run_checks(only=["serper", "ddg"])["results"]
        self.assertEqual(results["serper"]["status"], "fail")
        self.assertIn(results["ddg"]["status"], {"pass", "warn"})

    def test_sample_is_short_and_redacted(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        long_snippet = "api_key=SECRETVALUE " + "x" * 1000
        self.fake.routes["google.serper.dev"] = (200, {"organic": [
            {"position": 1, "title": "t", "link": "https://a.example/", "snippet": long_snippet}]})
        res = self.run_only("serper")["serper"]
        self.assertEqual(res["status"], "pass")
        self.assertLessEqual(len(res["sample"]), 300)
        self.assertNotIn("SECRETVALUE", res["sample"])
        self.assertNotIn("SECRETVALUE", json.dumps(res))


class TestOtherShapes(Base):
    def test_crux_404_passes_with_note(self):
        os.environ["GOOGLE_API_KEY"] = "google-test-key-1"
        self.fake.routes["chromeuxreport.googleapis.com"] = (404, {"error": "not found"})
        res = self.run_only("crux")["crux"]
        self.assertEqual(res["status"], "pass", res)
        self.assertIn("404", res["note"])
        self.assertEqual(res["problems"], [])

    def test_ai_answer_with_zero_citations_warns(self):
        os.environ["PERPLEXITY_API_KEY"] = "pplx-test-key-1"
        self.fake.routes["api.perplexity.ai"] = (200, {"choices": [{"message": {"content": "Paris"}}],
                                                       "citations": []})
        res = self.run_only("perplexity")["perplexity"]
        self.assertEqual(res["status"], "warn", res)
        self.assertIn("this engine returned no sources for this question", res["note"])

    def test_ai_answer_with_citations_passes(self):
        os.environ["PERPLEXITY_API_KEY"] = "pplx-test-key-1"
        self.fake.routes["api.perplexity.ai"] = (200, {"choices": [{"message": {"content": "Paris"}}],
                                                       "citations": ["https://fr.example/paris"]})
        self.assertEqual(self.run_only("perplexity")["perplexity"]["status"], "pass")

    def test_indexnow_configured_is_skipped_without_http(self):
        os.environ["INDEXNOW_KEY"] = "indexnow-test-key-1"
        res = self.run_only("indexnow")["indexnow"]
        self.assertEqual(res["status"], "skipped")
        self.assertEqual(res["reason"], "write-only provider; not exercised by self-check")
        self.assertEqual(self.fake.calls, [])

    def test_gsc_empty_list_passes_with_note(self):
        res = self.run_only("gsc")["gsc"]
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["note"], "service account has no Search Console properties yet")


class TestRunnerOptions(Base):
    def test_only_filters_by_attribute_name(self):
        results = self.run_only("ddg")
        self.assertEqual(set(results), {"ddg"})

    def test_unknown_only_name_is_an_error(self):
        with self.assertRaises(ValueError):
            selfcheck.run_checks(only=["nosuch"])

    def test_include_paid_false_skips_paid_but_runs_free(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        os.environ["GOOGLE_API_KEY"] = "google-test-key-1"
        self.fake.routes["google.serper.dev"] = (200, SERPER_OK)
        self.fake.routes["pagespeedonline"] = (200, {
            "lighthouseResult": {"categories": {"performance": {"score": 0.9}}},
            "loadingExperience": {"metrics": {}}})
        results = selfcheck.run_checks(only=["serper", "psi", "ddg"], include_paid=False)["results"]
        self.assertEqual(results["serper"]["status"], "skipped")
        self.assertEqual(results["serper"]["reason"], "paid call skipped")
        self.assertNotIn("google.serper.dev", self.fake.hosts_called())
        self.assertIn(results["psi"]["status"], {"pass", "warn"})
        self.assertIn(results["ddg"]["status"], {"pass", "warn"})


class TestMain(Base):
    def _main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = selfcheck.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_returns_1_when_a_check_fails(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        self.fake.routes["google.serper.dev"] = (500, {"message": "down"})
        code, out, _ = self._main(["--only", "serper"])
        self.assertEqual(code, 1)
        self.assertIn("summary: pass=0 warn=0 fail=1", out)

    def test_returns_0_when_nothing_fails(self):
        code, _, _ = self._main(["--only", "ddg"])
        self.assertEqual(code, 0)

    def test_json_output_is_the_full_report(self):
        code, out, _ = self._main(["--only", "ddg", "--json"])
        report = json.loads(out)
        self.assertEqual(code, 0)
        self.assertIn("ddg", report["results"])
        self.assertIn("summary", report)

    def test_unknown_name_returns_2(self):
        code, _, err = self._main(["--only", "nosuch"])
        self.assertEqual(code, 2)
        self.assertIn("unknown provider", err)

    def test_states_paid_call_count_unless_free_only(self):
        os.environ["SERPER_API_KEY"] = "serper-test-key-1"
        self.fake.routes["google.serper.dev"] = (200, SERPER_OK)
        _, _, err = self._main(["--only", "serper,ddg"])
        self.assertIn("1 configured provider(s) will make paid or quota-consuming calls", err)
        self.fake.calls = []
        _, _, err = self._main(["--only", "serper,ddg", "--free-only"])
        self.assertIn("free-only", err)
        self.assertNotIn("google.serper.dev", self.fake.hosts_called())


if __name__ == "__main__":
    unittest.main()
