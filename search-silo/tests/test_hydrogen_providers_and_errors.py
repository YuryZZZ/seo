"""Offline tests for error handling, fallback paths, gsc_ai brief matching, and provider defensive checks."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api, export_brief, fastapi_llm, http, silo_mapper
from search_silo.errors import NotConfigured, ProviderError
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.providers import gsc as gsc_mod
from search_silo.providers.gsc import GoogleSearchConsole
from search_silo.providers.serp import SerpApi, Serper
from search_silo.providers.serp_features import SerpApiFeatures
from search_silo.registry import Registry
from search_silo.store import Store


class ApiFallbackErrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "silo.db")
        self.client = TestClient(api.app, raise_server_exceptions=False)
        self.headers = {"Authorization": "Bearer test-tok"}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_error_constructors_require_arguments(self) -> None:
        nc = NotConfigured("serper", ["SERPER_API_KEY"])
        self.assertIn("SERPER_API_KEY", str(nc))
        pe = ProviderError("serpapi", 200, "bad request")
        self.assertEqual(pe.status, 200)
        self.assertIn("serpapi HTTP 200: bad request", str(pe))

    def test_chat_unconfigured_returns_503_json(self) -> None:
        with patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": "test-tok", "SEARCH_SILO_DB": self.db_path}, clear=True), \
             patch.object(fastapi_llm, "is_configured", return_value=False), \
             patch.object(api.reg.gemini, "is_configured", return_value=False):
            resp = self.client.post("/silo/chat", headers=self.headers, json={"message": "Build silo"})
        self.assertEqual(resp.status_code, 503, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "not_configured")
        self.assertIn("silo_chat", body["detail"])

    def test_chat_langflow_fails_no_fallback_returns_502_json(self) -> None:
        with patch.dict(os.environ, {
            "SEARCH_SILO_API_TOKEN": "test-tok",
            "LANGFLOW_URL": "https://langflow.example",
            "SEARCH_SILO_DB": self.db_path,
        }, clear=True), \
             patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("langflow down")), \
             patch.object(fastapi_llm, "is_configured", return_value=False), \
             patch.object(api.reg.gemini, "is_configured", return_value=False):
            resp = self.client.post(
                "/silo/chat",
                headers=self.headers,
                json={"message": "Build silo", "flow_id": "flow-1"},
            )
        self.assertEqual(resp.status_code, 502, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "error")
        self.assertIn("langflow", body["detail"].lower())

    def test_chat_langflow_and_fastapi_fallback_fail_returns_502_json(self) -> None:
        with patch.dict(os.environ, {
            "SEARCH_SILO_API_TOKEN": "test-tok",
            "LANGFLOW_URL": "https://langflow.example",
            "SEARCH_SILO_DB": self.db_path,
        }, clear=True), \
             patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("langflow timeout")), \
             patch.object(fastapi_llm, "is_configured", return_value=True), \
             patch.object(fastapi_llm, "chat_completion", side_effect=ProviderError("fastapi_llm_proxy", 503, "proxy overloaded")):
            resp = self.client.post(
                "/silo/chat",
                headers=self.headers,
                json={"message": "Build silo", "flow_id": "flow-1", "model": "claude-sonnet-5-5"},
            )
        self.assertEqual(resp.status_code, 502, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "error")
        self.assertIn("Langflow failed", body["detail"])
        self.assertIn("proxy overloaded", body["detail"])

    def test_chat_langflow_and_gemini_fallback_fail_returns_502_json(self) -> None:
        with patch.dict(os.environ, {
            "SEARCH_SILO_API_TOKEN": "test-tok",
            "LANGFLOW_URL": "https://langflow.example",
            "SEARCH_SILO_DB": self.db_path,
        }, clear=True), \
             patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("langflow timeout")), \
             patch.object(fastapi_llm, "is_configured", return_value=False), \
             patch.object(api.reg.gemini, "is_configured", return_value=True), \
             patch.object(api.reg.gemini, "ask", side_effect=RuntimeError("vertex unreachable")):
            resp = self.client.post(
                "/silo/chat",
                headers=self.headers,
                json={"message": "Build silo", "flow_id": "flow-1", "model": "gemini-4-carbon"},
            )
        self.assertEqual(resp.status_code, 502, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "error")
        self.assertIn("Langflow failed", body["detail"])

    def test_generate_page_unconfigured_returns_503_json(self) -> None:
        with patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": "test-tok", "SEARCH_SILO_DB": self.db_path}, clear=True), \
             patch.object(fastapi_llm, "is_configured", return_value=False), \
             patch.object(api.reg.gemini, "is_configured", return_value=False):
            resp = self.client.post(
                "/silo/generate-page",
                headers=self.headers,
                json={
                    "own_domain": "red.example",
                    "keyword": "loft conversion",
                    "slug": "/loft-conversion/",
                    "title": "Loft Conversion Guide",
                },
            )
        self.assertEqual(resp.status_code, 503, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "not_configured")

    def test_generate_page_langflow_fails_no_fallback_returns_502_json(self) -> None:
        with patch.dict(os.environ, {
            "SEARCH_SILO_API_TOKEN": "test-tok",
            "LANGFLOW_URL": "https://langflow.example",
            "SEARCH_SILO_DB": self.db_path,
        }, clear=True), \
             patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("langflow down")), \
             patch.object(fastapi_llm, "is_configured", return_value=False), \
             patch.object(api.reg.gemini, "is_configured", return_value=False):
            resp = self.client.post(
                "/silo/generate-page",
                headers=self.headers,
                json={
                    "own_domain": "red.example",
                    "keyword": "loft conversion",
                    "slug": "/loft-conversion/",
                    "title": "Loft Conversion Guide",
                    "flow_id": "flow-1",
                },
            )
        self.assertEqual(resp.status_code, 502, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "error")
        self.assertIn("Langflow failed", body["detail"])


class GscAiExportBriefTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_gsc_generative_ai_strips_query_and_brief_matches_by_page(self) -> None:
        captured_bodies: list[dict] = []

        def fake_transport(method, url, headers, body, timeout):
            captured_bodies.append(json.loads(body.decode("utf-8")))
            return 200, json.dumps({
                "rows": [
                    {"keys": ["https://red.example/loft"], "clicks": 4, "impressions": 80, "ctr": 0.05},
                    {"keys": ["https://red.example/unrelated"], "clicks": 9, "impressions": 90, "ctr": 0.1},
                ]
            }).encode("utf-8")

        orig_t, orig_s, orig_tok = http.TRANSPORT, http.SLEEP, gsc_mod.google_access_token
        try:
            http.TRANSPORT, http.SLEEP = fake_transport, lambda _: None
            gsc_mod.google_access_token = lambda scopes: "tok"
            ai_rows = GoogleSearchConsole().search_analytics(
                "sc-domain:red.example",
                "2026-06-01",
                "2026-09-01",
                dimensions=["query", "page"],
                generative_ai=True,
            )
        finally:
            http.TRANSPORT, http.SLEEP, gsc_mod.google_access_token = orig_t, orig_s, orig_tok

        self.assertEqual(captured_bodies[0]["dimensions"], ["page"])
        self.assertEqual(captured_bodies[0]["scope"], "generativeAi")
        self.assertIsNone(ai_rows[0].keys.get("query"))

        self.store.save_serp(
            SerpResponse(
                "google",
                "serper",
                "loft conversion",
                items=[SerpItem(2, "Loft", "https://red.example/loft/")],
                extras={"people_also_ask": ["Cost?"], "related_searches": ["loft cost"]},
            ),
            "gb",
        )
        self.store.save_owned("sc-domain:red.example", "gsc_ai", ai_rows, "2026-06-01", "2026-09-01")
        brief = export_brief.keyword_brief(self.store, "loft conversion", "red.example")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 4)
        self.assertNotIn("no AI-feature Search Console rows for this keyword", brief["missing_data"])
        self.assertNotIn("gsc_generative_ai", brief["missing_data_map"])

    def test_gsc_ai_matches_via_gsc_query_page_and_reports_zero_for_unmatched_page(self) -> None:
        self.store.save_serp(
            SerpResponse("google", "serper", "extension cost", items=[SerpItem(1, "R1", "https://rival.example/ext")]),
            "gb",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc",
            [MetricRow(keys={"query": "extension cost", "page": "https://red.example/ext"}, clicks=5, impressions=50)],
            "2026-06-01",
            "2026-09-01",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc_ai",
            [MetricRow(keys={"page": "https://red.example/ext"}, clicks=6, impressions=30)],
            "2026-06-01",
            "2026-09-01",
        )
        brief = export_brief.keyword_brief(self.store, "extension cost", "red.example")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 6)
        self.assertNotIn("gsc_generative_ai", brief["missing_data_map"])

        # Keyword whose page is known, while gsc_ai only has other pages -> 0 clicks, not missing
        self.store.save_serp(
            SerpResponse("google", "serper", "roof repair", items=[SerpItem(3, "Roof", "https://red.example/roof")]),
            "gb",
        )
        brief_zero = export_brief.keyword_brief(self.store, "roof repair", "red.example")
        self.assertEqual(brief_zero["own"]["ai_feature_clicks"], 0)
        self.assertNotIn("gsc_generative_ai", brief_zero["missing_data_map"])

    def test_gsc_ai_site_level_rows_without_page_reported_accurately(self) -> None:
        self.store.save_serp(
            SerpResponse("google", "serper", "planning permission", items=[SerpItem(1, "R1", "https://rival.example/plan")]),
            "gb",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc_ai",
            [MetricRow(keys={"date": "2026-08-01"}, clicks=11, impressions=120)],
            "2026-06-01",
            "2026-09-01",
        )
        brief = export_brief.keyword_brief(self.store, "planning permission", "red.example")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 11)
        self.assertNotIn("gsc_generative_ai", brief["missing_data_map"])


class ProviderDefensiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.SLEEP = lambda _: None

    def tearDown(self) -> None:
        http.TRANSPORT, http.SLEEP = self._t, self._s

    def test_serper_http200_error_and_null_lists(self) -> None:
        with patch.dict(os.environ, {"SERPER_API_KEY": "serper-secret-key"}):
            http.TRANSPORT = lambda *a, **kw: (
                200,
                json.dumps({"message": "Unauthorized api_key=serper-secret-key", "statusCode": 403}).encode("utf-8"),
            )
            with self.assertRaises(ProviderError) as ctx:
                Serper().search("loft conversion")
            self.assertNotIn("serper-secret-key", str(ctx.exception))

            http.TRANSPORT = lambda *a, **kw: (
                200,
                json.dumps({
                    "organic": [None, {"position": None, "title": None, "link": "https://a.example/", "snippet": None}],
                    "peopleAlsoAsk": None,
                    "relatedSearches": None,
                }).encode("utf-8"),
            )
            res = Serper().search("loft conversion")
            self.assertEqual(len(res.items), 1)
            self.assertEqual(res.items[0].position, 2)
            self.assertEqual(res.items[0].title, "")
            self.assertEqual(res.extras, {"people_also_ask": [], "related_searches": []})

    def test_serpapi_error_redaction_and_null_lists(self) -> None:
        secret = "SERPAPI-SECRET-XYZ"
        with patch.dict(os.environ, {"SERPAPI_KEY": secret}):
            http.TRANSPORT = lambda *a, **kw: (
                200,
                json.dumps({"error": f"Invalid API key api_key={secret}"}).encode("utf-8"),
            )
            with self.assertRaises(ProviderError) as ctx:
                SerpApi().search("loft conversion", engine="google")
            self.assertNotIn(secret, str(ctx.exception))

            http.TRANSPORT = lambda *a, **kw: (
                200,
                json.dumps({
                    "organic_results": None,
                    "related_questions": None,
                    "related_searches": None,
                }).encode("utf-8"),
            )
            res = SerpApi().search("loft conversion", engine="google")
            self.assertEqual(res.items, [])
            self.assertEqual(res.extras, {"people_also_ask": [], "related_searches": []})

    def test_serp_features_handles_null_position(self) -> None:
        with patch.dict(os.environ, {"SERPAPI_KEY": "test-key"}):
            http.TRANSPORT = lambda *a, **kw: (
                200,
                json.dumps({
                    "organic_results": [
                        {"position": 1, "link": "https://other.example/"},
                        {"position": None, "link": "https://www.acme.example/loft"},
                    ]
                }).encode("utf-8"),
            )
            out = SerpApiFeatures().features("loft conversion", own_domain="acme.example")
            self.assertEqual(out["organic_own_position"], 2)

    def test_registry_unknown_engine_returns_not_supported(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            res = Registry().serp("loft conversion", "askjeeves")
            self.assertEqual(res.status, "not_supported")
        with patch.dict(os.environ, {"SERPAPI_KEY": "test-key"}, clear=True):
            res2 = Registry().serp("loft conversion", "askjeeves")
            self.assertEqual(res2.status, "not_supported")


if __name__ == "__main__":
    unittest.main()
