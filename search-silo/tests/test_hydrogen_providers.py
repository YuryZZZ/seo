"""Offline regression tests for provider error handling, registry, selfcheck probes, and envfile."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import shutil
import tempfile
import unittest

from search_silo import envfile, http, selfcheck
from search_silo.errors import ProviderError
from search_silo.providers.keyword_volume import DataForSeoKeywords
from search_silo.providers.serp import BraveSearch, DuckDuckGoInstantAnswer, SerpApi, Serper
from search_silo.providers.serp_features import SerpApiFeatures
from search_silo.registry import Registry

KEYS = [
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
    "LANGFLOW_URL",
    "LANGFLOW_API_KEY",
    "DEFAULT_LANGFLOW_FLOW_ID",
]


class FakeTransport:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.routes: dict[str, tuple[int, dict]] = {}

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None, timeout: float):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        for key, resp in self.routes.items():
            if key in url:
                status, payload = resp
                return status, json.dumps(payload).encode("utf-8")
        return 404, b"{}"


class BaseProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = FakeTransport()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda _s: None

    def tearDown(self) -> None:
        http.TRANSPORT, http.SLEEP = self._t, self._s
        for k in KEYS:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v


class TestSerpProviderHardening(BaseProviderTest):
    def test_serper_http_200_error_raises_redacted_provider_error(self) -> None:
        os.environ["SERPER_API_KEY"] = "serper-key-1"
        self.fake.routes["google.serper.dev"] = (
            200,
            {"error": "bad credentials api_key=SECRET_SERPER_999 sk-secret123456"},
        )
        with self.assertRaises(ProviderError) as ctx:
            Serper().search("loft conversion")
        self.assertEqual(ctx.exception.status, 200)
        self.assertNotIn("SECRET_SERPER_999", str(ctx.exception))
        self.assertNotIn("sk-secret123456", str(ctx.exception))

    def test_serper_null_lists_and_null_position_handled(self) -> None:
        os.environ["SERPER_API_KEY"] = "serper-key-1"
        self.fake.routes["google.serper.dev"] = (
            200,
            {
                "organic": [{"position": None, "title": "T", "link": "https://a.example/", "snippet": "S"}],
                "peopleAlsoAsk": None,
                "relatedSearches": None,
            },
        )
        resp = Serper().search("loft conversion")
        self.assertEqual(resp.status, "ok")
        self.assertEqual(len(resp.items), 1)
        self.assertEqual(resp.items[0].position, 1)
        self.assertEqual(resp.extras, {"people_also_ask": [], "related_searches": []})

    def test_serpapi_http_200_error_is_redacted(self) -> None:
        os.environ["SERPAPI_KEY"] = "serpapi-secret-1234"
        self.fake.routes["serpapi.com"] = (
            200,
            {"error": "Invalid key api_key=serpapi-secret-1234 sk-abc12345678"},
        )
        with self.assertRaises(ProviderError) as ctx:
            SerpApi().search("loft", engine="google")
        self.assertEqual(ctx.exception.status, 200)
        self.assertNotIn("serpapi-secret-1234", str(ctx.exception))
        self.assertNotIn("sk-abc12345678", str(ctx.exception))

    def test_serpapi_brave_ddg_null_lists_handled(self) -> None:
        os.environ["SERPAPI_KEY"] = "serpapi-key"
        os.environ["BRAVE_SEARCH_API_KEY"] = "brave-key"
        self.fake.routes["serpapi.com"] = (
            200,
            {
                "organic_results": [{"position": None, "title": "S", "link": "https://s.example/", "snippet": ""}],
                "related_questions": None,
                "related_searches": None,
            },
        )
        self.fake.routes["api.search.brave.com"] = (200, {"web": None})
        self.fake.routes["api.duckduckgo.com"] = (200, {"Heading": "H", "AbstractText": "", "RelatedTopics": None})

        sr = SerpApi().search("q", engine="bing")
        self.assertEqual(sr.items[0].position, 1)
        self.assertEqual(sr.extras, {"people_also_ask": [], "related_searches": []})

        br = BraveSearch().search("q")
        self.assertEqual(br.items, [])

        ddg = DuckDuckGoInstantAnswer().answer("q")
        self.assertEqual(ddg["related_topics"], [])

    def test_serp_features_null_organic_position_falls_back_to_index(self) -> None:
        os.environ["SERPAPI_KEY"] = "serpapi-key"
        self.fake.routes["serpapi.com"] = (
            200,
            {
                "organic_results": [
                    {"position": 1, "link": "https://other.example/"},
                    {"position": None, "link": "https://www.own.example/page"},
                ]
            },
        )
        out = SerpApiFeatures().features("q", own_domain="own.example")
        self.assertEqual(out["organic_own_position"], 2)

    def test_dataforseo_keywords_http_200_error_is_redacted(self) -> None:
        os.environ["DATAFORSEO_LOGIN"] = "dfs-user"
        os.environ["DATAFORSEO_PASSWORD"] = "dfs-secret-pw-999"
        self.fake.routes["api.dataforseo.com"] = (
            200,
            {
                "status_code": 40100,
                "status_message": "Auth failed password=dfs-secret-pw-999 sk-dfs12345678",
            },
        )
        with self.assertRaises(ProviderError) as ctx:
            DataForSeoKeywords().volumes(["seo audit"])
        self.assertEqual(ctx.exception.status, 40100)
        self.assertNotIn("dfs-secret-pw-999", str(ctx.exception))
        self.assertNotIn("sk-dfs12345678", str(ctx.exception))


class TestRegistrySerpRouting(BaseProviderTest):
    def test_unknown_engine_returns_not_supported(self) -> None:
        resp = Registry().serp("q", "askjeeves")
        self.assertEqual(resp.status, "not_supported")
        self.assertIn("not supported", resp.detail)
        self.assertEqual(self.fake.calls, [])

    def test_known_unconfigured_engine_still_returns_not_configured(self) -> None:
        resp = Registry().serp("q", "bing")
        self.assertEqual(resp.status, "not_configured")
        self.assertIn("SERPAPI_KEY", resp.detail)


class TestSelfcheckCloudProbes(BaseProviderTest):
    def test_fastapi_llm_and_langflow_skipped_when_unconfigured(self) -> None:
        results = selfcheck.run_checks(only=["fastapi_llm", "langflow"], include_paid=False)["results"]
        self.assertEqual(results["fastapi_llm"]["status"], "skipped")
        self.assertEqual(results["fastapi_llm"]["reason"], "not configured")
        self.assertEqual(results["fastapi_llm"]["missing"], ["STATELESS_LLM_PROXY_API_KEY", "STATELESS_LLM_PROXY_URL"])
        self.assertEqual(results["langflow"]["status"], "skipped")
        self.assertEqual(results["langflow"]["reason"], "not configured")
        self.assertEqual(results["langflow"]["missing"], ["LANGFLOW_URL"])
        self.assertEqual(self.fake.calls, [])

    def test_fastapi_llm_probe_runs_under_free_only_and_redacts_key(self) -> None:
        secret = "proxy-secret-xyz987"
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = secret
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://proxy.run.app/v1"
        self.fake.routes["proxy.run.app/v1/models"] = (200, {"data": [{"id": "claude-opus-5-5"}]})
        res = selfcheck.run_checks(only=["fastapi_llm"], include_paid=False)["results"]["fastapi_llm"]
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["cost"], "free")
        self.assertEqual(self.fake.calls[0]["method"], "GET")
        self.assertEqual(self.fake.calls[0]["url"], "https://proxy.run.app/v1/models")

        self.fake.routes["proxy.run.app/v1/models"] = (401, {"error": f"bad key {secret}"})
        bad = selfcheck.run_checks(only=["fastapi_llm"], include_paid=False)["results"]["fastapi_llm"]
        self.assertEqual(bad["status"], "fail")
        self.assertNotIn(secret, json.dumps(bad))

    def test_fastapi_llm_empty_models_warns(self) -> None:
        os.environ["STATELESS_LLM_PROXY_API_KEY"] = "proxy-secret-xyz987"
        os.environ["STATELESS_LLM_PROXY_URL"] = "https://stateless-llm-proxy.run.app/v1"
        self.fake.routes["stateless-llm-proxy"] = (200, {"data": []})
        res = selfcheck.run_checks(only=["fastapi_llm"], include_paid=False)["results"]["fastapi_llm"]
        self.assertEqual(res["status"], "warn")
        self.assertIn("no model ids", res["note"])

    def test_langflow_probe_pass_note_and_unhealthy_fail(self) -> None:
        lf_secret = "lf-secret-token-999"
        os.environ["LANGFLOW_URL"] = "https://langflow.run.app"
        os.environ["LANGFLOW_API_KEY"] = lf_secret
        self.fake.routes["langflow.run.app/health"] = (200, {"status": "ok"})
        res = selfcheck.run_checks(only=["langflow"], include_paid=False)["results"]["langflow"]
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["cost"], "free")
        self.assertIn("DEFAULT_LANGFLOW_FLOW_ID is unset", res["note"])
        self.assertEqual(self.fake.calls[0]["headers"]["x-api-key"], lf_secret)

        os.environ["DEFAULT_LANGFLOW_FLOW_ID"] = "flow-123"
        self.fake.routes["langflow.run.app/health"] = (200, {"status": "down", "detail": lf_secret})
        bad = selfcheck.run_checks(only=["langflow"], include_paid=False)["results"]["langflow"]
        self.assertEqual(bad["status"], "fail")
        self.assertNotIn(lf_secret, json.dumps(bad))


class TestEnvfileKnownKeys(unittest.TestCase):
    def test_cloud_and_llm_keys_are_in_known_keys_and_loaded(self) -> None:
        expected = {
            "VERTEX_PROJECT",
            "VERTEX_LOCATION",
            "GCP_PROJECT",
            "GOOGLE_CLOUD_PROJECT",
            "STATELESS_LLM_PROXY_API_KEY",
            "STATELESS_LLM_PROXY_URL",
            "LANGFLOW_URL",
            "LANGFLOW_API_KEY",
            "DEFAULT_LANGFLOW_FLOW_ID",
            "LANGFUSE_HOST",
            "LANGFUSE_BASE_URL",
            "LANGFUSE_PUBLIC_KEY",
            "LANGFUSE_SECRET_KEY",
            "VAULT_ENCRYPTION_KEY",
            "SESSION_SECRET_KEY",
            "ALLOWED_GOOGLE_EMAILS",
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "MS_CLIENT_ID",
            "MS_CLIENT_SECRET",
            "OAUTH_BROKER_BASE_URL",
            "PUBLIC_BASE_URL",
            "GCS_BRIEF_BUCKET",
        }
        self.assertEqual(sorted(expected - envfile.KNOWN_KEYS), [])

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        env_path = os.path.join(tmp, "cloud.env")
        with open(env_path, "w", encoding="utf-8") as fh:
            fh.write(
                "VERTEX_PROJECT=leadenrich-a2b9d\n"
                "STATELESS_LLM_PROXY_API_KEY=proxy-val\n"
                "LANGFLOW_URL=https://langflow.example\n"
                "DEFAULT_LANGFLOW_FLOW_ID=flow-1\n"
                "UNRELATED_KEY=ignored\n"
            )
        target: dict[str, str] = {}
        report = envfile.load([env_path], environ=target, allow=envfile.KNOWN_KEYS)
        self.assertEqual(target["VERTEX_PROJECT"], "leadenrich-a2b9d")
        self.assertEqual(target["STATELESS_LLM_PROXY_API_KEY"], "proxy-val")
        self.assertEqual(target["LANGFLOW_URL"], "https://langflow.example")
        self.assertEqual(target["DEFAULT_LANGFLOW_FLOW_ID"], "flow-1")
        self.assertNotIn("UNRELATED_KEY", target)
        self.assertEqual(
            report["loaded"],
            ["DEFAULT_LANGFLOW_FLOW_ID", "LANGFLOW_URL", "STATELESS_LLM_PROXY_API_KEY", "VERTEX_PROJECT"],
        )


if __name__ == "__main__":
    unittest.main()
