"""Focused tests for Backlog #1 (API/FastAPI LLM error types) and Backlog #3 (GSC generative_ai page matching)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import io
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api, export_brief, fastapi_llm, silo_mapper
from search_silo.errors import NotConfigured, ProviderError
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.providers.gsc import GoogleSearchConsole
from search_silo.store import Store


class ApiErrorContractTests(unittest.TestCase):
    def _env(self, db_path: str, **extra: str) -> dict[str, str]:
        base = {
            "SEARCH_SILO_API_TOKEN": "test-tok",
            "SEARCH_SILO_DB": db_path,
            "DEFAULT_LANGFLOW_FLOW_ID": "",
            "LANGFLOW_URL": "",
            "STATELESS_LLM_PROXY_API_KEY": "",
            "STATELESS_LLM_PROXY_URL": "",
            "VERTEX_PROJECT": "",
            "GEMINI_API_KEY": "",
            "K_SERVICE": "",
        }
        base.update(extra)
        return base

    def test_silo_chat_returns_503_json_when_unconfigured(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            with patch.dict(os.environ, self._env(db_path), clear=False), \
                 patch.object(api.reg.gemini, "is_configured", return_value=False), \
                 patch.object(fastapi_llm, "is_configured", return_value=False):
                client = TestClient(api.app, raise_server_exceptions=False)
                r = client.post(
                    "/silo/chat",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"message": "hello"},
                )
        self.assertEqual(r.status_code, 503, r.text)
        body = r.json()
        self.assertEqual(body["status"], "not_configured")
        self.assertIn("silo_chat", body["detail"])

    def test_silo_chat_returns_502_json_when_langflow_fails_and_no_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            with patch.dict(os.environ, self._env(db_path, DEFAULT_LANGFLOW_FLOW_ID="flow-1"), clear=False), \
                 patch.object(silo_mapper, "trigger_langflow", side_effect=TimeoutError()), \
                 patch.object(api.reg.gemini, "is_configured", return_value=False), \
                 patch.object(fastapi_llm, "is_configured", return_value=False):
                client = TestClient(api.app, raise_server_exceptions=False)
                r = client.post(
                    "/silo/chat",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"message": "hello", "model": "gemini-4-carbon"},
                )
        self.assertEqual(r.status_code, 502, r.text)
        body = r.json()
        self.assertEqual(body["status"], "error")
        self.assertIn("TimeoutError", body["detail"])

    def test_silo_chat_returns_502_redacted_when_langflow_and_fastapi_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            err = ProviderError("fastapi_llm_proxy", 504, "gateway timeout api_key=secret123")
            with patch.dict(os.environ, self._env(db_path, DEFAULT_LANGFLOW_FLOW_ID="flow-1"), clear=False), \
                 patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("lf down sk-abc123456789")), \
                 patch.object(fastapi_llm, "is_configured", return_value=True), \
                 patch.object(fastapi_llm, "chat_completion", side_effect=err):
                client = TestClient(api.app, raise_server_exceptions=False)
                r = client.post(
                    "/silo/chat",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"message": "hello", "model": "claude-opus-5-5"},
                )
        self.assertEqual(r.status_code, 502, r.text)
        body = r.json()
        self.assertEqual(body["status"], "error")
        self.assertNotIn("secret123", body["detail"])
        self.assertNotIn("sk-abc123456789", body["detail"])
        self.assertIn("fastapi_llm_proxy", body["detail"])

    def test_generate_page_returns_503_when_unconfigured_and_502_when_langflow_fails_no_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            payload = {
                "own_domain": "example.com",
                "keyword": "seo audit",
                "slug": "/services/seo-audit/",
                "title": "SEO Audit Services",
                "model": "claude-sonnet-5-5",
            }
            with patch.dict(os.environ, self._env(db_path), clear=False), \
                 patch.object(api.reg.gemini, "is_configured", return_value=False), \
                 patch.object(fastapi_llm, "is_configured", return_value=False):
                client = TestClient(api.app, raise_server_exceptions=False)
                r_503 = client.post(
                    "/silo/generate-page",
                    headers={"Authorization": "Bearer test-tok"},
                    json=payload,
                )
            self.assertEqual(r_503.status_code, 503, r_503.text)
            self.assertEqual(r_503.json()["status"], "not_configured")

            with patch.dict(os.environ, self._env(db_path, DEFAULT_LANGFLOW_FLOW_ID="flow-1"), clear=False), \
                 patch.object(silo_mapper, "trigger_langflow", side_effect=TimeoutError()), \
                 patch.object(api.reg.gemini, "is_configured", return_value=False), \
                 patch.object(fastapi_llm, "is_configured", return_value=False):
                client = TestClient(api.app, raise_server_exceptions=False)
                r_502 = client.post(
                    "/silo/generate-page",
                    headers={"Authorization": "Bearer test-tok"},
                    json=payload,
                )
            self.assertEqual(r_502.status_code, 502, r_502.text)
            self.assertEqual(r_502.json()["status"], "error")
            self.assertIn("TimeoutError", r_502.json()["detail"])

    def test_generate_page_returns_502_when_langflow_and_fastapi_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            payload = {
                "own_domain": "example.com",
                "keyword": "seo audit",
                "slug": "/services/seo-audit/",
                "title": "SEO Audit Services",
                "model": "claude-sonnet-5-5",
            }
            with patch.dict(os.environ, self._env(db_path, DEFAULT_LANGFLOW_FLOW_ID="flow-1"), clear=False), \
                 patch.object(silo_mapper, "trigger_langflow", side_effect=TimeoutError()), \
                 patch.object(fastapi_llm, "is_configured", return_value=True), \
                 patch.object(fastapi_llm, "chat_completion", side_effect=ProviderError("fastapi_llm_proxy", 502, "upstream down")):
                client = TestClient(api.app, raise_server_exceptions=False)
                r = client.post(
                    "/silo/generate-page",
                    headers={"Authorization": "Bearer test-tok"},
                    json=payload,
                )
        self.assertEqual(r.status_code, 502, r.text)
        self.assertEqual(r.json()["status"], "error")
        self.assertIn("TimeoutError", r.json()["detail"])

    def test_fastapi_llm_error_classes_and_non_dict_json(self) -> None:
        with patch.dict(os.environ, {"STATELESS_LLM_PROXY_API_KEY": "", "STATELESS_LLM_PROXY_URL": ""}, clear=False):
            with self.assertRaises(NotConfigured) as cm:
                fastapi_llm.chat_completion("claude-opus-5-5", "hi")
            self.assertEqual(cm.exception.provider, "fastapi_llm_proxy")

        class _FakeResp:
            def __init__(self, body: bytes):
                self._body = body
            def read(self) -> bytes:
                return self._body
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch.dict(os.environ, {
            "STATELESS_LLM_PROXY_API_KEY": "k-secret",
            "STATELESS_LLM_PROXY_URL": "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1",
        }, clear=False):
            with patch.object(fastapi_llm, "_open_no_redirect", return_value=_FakeResp(b"[]")):
                with self.assertRaises(ProviderError) as cm2:
                    fastapi_llm.chat_completion("claude-opus-5-5", "hi")
                self.assertIn("unexpected JSON type list", str(cm2.exception))

            http_err = urllib.error.HTTPError(
                "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1/chat/completions",
                503,
                "Service Unavailable",
                {},
                io.BytesIO(b"busy"),
            )
            with patch.object(fastapi_llm, "_open_no_redirect", side_effect=http_err):
                with self.assertRaises(ProviderError) as cm3:
                    fastapi_llm.chat_completion("claude-opus-5-5", "hi")
                self.assertEqual(cm3.exception.status, 503)


class GscGenerativeAiBriefTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self) -> None:
        self.store.close()

    def test_real_gsc_generative_ai_page_rows_match_keyword_pages(self) -> None:
        kw = "construction adjudication"
        self.store.save_serp(
            SerpResponse(
                "google",
                "serper",
                kw,
                items=[
                    SerpItem(1, "Rival", "https://rival.example/adjudication"),
                    SerpItem(2, "Own", "https://red.example/services/adjudication"),
                ],
                extras={"people_also_ask": ["How long does adjudication take?"], "related_searches": ["adjudication cost"]},
            ),
            "gb",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc",
            [MetricRow({"query": kw, "page": "https://red.example/services/adjudication"}, 12, 200, 0.06, 2.0)],
            "2026-09-01",
            "2026-11-30",
        )
        # Produce gsc_ai rows via GoogleSearchConsole.search_analytics(..., generative_ai=True)
        gsc = GoogleSearchConsole()
        seen_bodies: list[dict] = []

        def fake_call(method: str, path: str, body=None):
            seen_bodies.append(body)
            return {
                "rows": [
                    {"keys": ["https://www.red.example/services/adjudication/"], "clicks": 9.0, "impressions": 90.0, "ctr": 0.1},
                    {"keys": ["https://red.example/unrelated"], "clicks": 40.0, "impressions": 400.0, "ctr": 0.1},
                ]
            }

        with patch.object(gsc, "_call", side_effect=fake_call):
            ai_rows = gsc.search_analytics(
                "sc-domain:red.example",
                "2026-09-01",
                "2026-11-30",
                dimensions=["query", "page"],
                generative_ai=True,
            )

        self.assertEqual(seen_bodies[0]["dimensions"], ["page"])
        self.assertEqual(seen_bodies[0]["scope"], "generativeAi")
        self.assertIsNone(ai_rows[0].keys.get("query"))

        # Older overlapping window must NOT be summed with the latest window
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc_ai",
            [MetricRow({"page": "https://red.example/services/adjudication"}, 99.0, 990.0, 0.1, None)],
            "2026-08-31",
            "2026-11-29",
        )
        self.store.save_owned("sc-domain:red.example", "gsc_ai", ai_rows, "2026-09-01", "2026-11-30")
        # Different domain with substring overlap must NOT leak
        self.store.save_owned(
            "sc-domain:myred.example",
            "gsc_ai",
            [MetricRow({"page": "https://myred.example/services/adjudication"}, 500.0, 1000.0, 0.5, None)],
            "2026-09-01",
            "2026-11-30",
        )

        brief = export_brief.keyword_brief(self.store, kw, "red.example", country="gb")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 9.0)
        self.assertNotIn("no AI-feature Search Console rows for this keyword", brief["missing_data"])
        self.assertNotIn("gsc_generative_ai", brief["missing_data_map"])

    def test_gsc_ai_zero_clicks_when_own_page_known_but_absent_from_site_genai_pages(self) -> None:
        kw = "jct review"
        self.store.save_serp(
            SerpResponse("google", "serper", kw, items=[SerpItem(3, "Own", "https://red.example/jct")]),
            "gb",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc_ai",
            [MetricRow({"page": "https://red.example/other-page"}, 5.0, 50.0, 0.1, None)],
            "2026-09-01",
            "2026-11-30",
        )
        brief = export_brief.keyword_brief(self.store, kw, "red.example", country="gb")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 0)
        self.assertNotIn("no AI-feature Search Console rows for this keyword", brief["missing_data"])
        self.assertNotIn("gsc_generative_ai", brief["missing_data_map"])

    def test_gsc_ai_unmatched_when_keyword_has_no_own_pages(self) -> None:
        kw = "new keyword"
        self.store.save_serp(
            SerpResponse("google", "serper", kw, items=[SerpItem(1, "Rival", "https://rival.example/new")]),
            "gb",
        )
        self.store.save_owned(
            "sc-domain:red.example",
            "gsc_ai",
            [MetricRow({"page": "https://red.example/other-page"}, 5.0, 50.0, 0.1, None)],
            "2026-09-01",
            "2026-11-30",
        )
        brief = export_brief.keyword_brief(self.store, kw, "red.example", country="gb")
        self.assertIsNone(brief["own"]["ai_feature_clicks"])
        self.assertEqual(brief["missing_data_map"].get("gsc_generative_ai"), "no_genai_rows")

    def test_s4_site_scoped_store_preserves_gsc_ai_page_matching_and_unmatched_none(self) -> None:
        db_path = os.path.join(self.tmp, "shared_s4.db")
        red = Store(db_path, site_domain="red.example")
        blue = Store(db_path, site_domain="blue.example")
        try:
            blue.save_serp(
                SerpResponse("google", "serper", "roof repair", items=[SerpItem(1, "Blue", "https://blue.example/roof")]),
                "gb",
            )
            blue.save_owned(
                "sc-domain:blue.example",
                "gsc_ai",
                [MetricRow({"page": "https://blue.example/roof"}, 77.0, 770.0, 0.1, None)],
                "2026-09-01",
                "2026-11-30",
            )
            red.save_serp(
                SerpResponse("google", "serper", "roof repair", items=[SerpItem(2, "Red", "https://red.example/roof")]),
                "gb",
            )
            red.save_serp(
                SerpResponse("google", "serper", "unmatched kw", items=[SerpItem(1, "Rival", "https://rival.example/u")]),
                "gb",
            )
            red.save_owned(
                "sc-domain:red.example",
                "gsc_ai",
                [MetricRow({"page": "https://red.example/roof"}, 4.0, 40.0, 0.1, None)],
                "2026-09-01",
                "2026-11-30",
            )

            matched = export_brief.keyword_brief(red, "roof repair", "red.example", country="gb")
            self.assertEqual(matched["own"]["ai_feature_clicks"], 4.0)

            unmatched = export_brief.keyword_brief(red, "unmatched kw", "red.example", country="gb")
            self.assertIsNone(unmatched["own"]["ai_feature_clicks"])
            self.assertEqual(unmatched["missing_data_map"].get("gsc_generative_ai"), "no_genai_rows")
        finally:
            red.close()
            blue.close()


if __name__ == "__main__":
    unittest.main()
