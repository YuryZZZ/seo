"""Offline malformed-input hardening tests for providers/{serp,gsc,backlinks,google_public}.py (TASK-181)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import math
import os
import unittest

from search_silo import http
from search_silo.errors import ProviderError
from search_silo.models import MetricRow
from search_silo.providers import backlinks as bl_mod
from search_silo.providers import google_public as gp_mod
from search_silo.providers import gsc as gsc_mod
from search_silo.providers import serp as serp_mod

ENV_KEYS = (
    "BRAVE_SEARCH_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "GOOGLE_API_KEY",
)


class _ProviderTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.orig_transport = http.TRANSPORT
        self.orig_sleep = http.SLEEP
        self.orig_gsc_token = gsc_mod.google_access_token
        http.SLEEP = lambda _s: None
        gsc_mod.google_access_token = lambda scopes: "test-gsc-token"

    def tearDown(self) -> None:
        http.TRANSPORT = self.orig_transport
        http.SLEEP = self.orig_sleep
        gsc_mod.google_access_token = self.orig_gsc_token
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


class TestSerpProvidersMalformedInput(_ProviderTestBase):
    def test_pos_rejects_bool_nan_and_inf(self) -> None:
        self.assertEqual(serp_mod._pos(True, 5), 5)
        self.assertEqual(serp_mod._pos(False, 5), 5)
        self.assertEqual(serp_mod._pos(float("nan"), 5), 5)
        self.assertEqual(serp_mod._pos(float("inf"), 5), 5)
        self.assertEqual(serp_mod._pos("bad", 5), 5)
        self.assertEqual(serp_mod._pos("3", 5), 3)

    def test_brave_and_ddg_handle_non_dict_and_malformed_lists(self) -> None:
        os.environ["BRAVE_SEARCH_API_KEY"] = "test-brave"
        http.TRANSPORT = lambda m, u, h, b, t: (200, b'["not-a-dict"]')
        with self.assertRaises(ProviderError):
            serp_mod.BraveSearch().search("seo")

        http.TRANSPORT = lambda m, u, h, b, t: (
            200,
            json.dumps({"web": {"results": ["bad", {"title": "OK", "url": "https://example.com"}]}}).encode(),
        )
        res = serp_mod.BraveSearch().search("seo")
        self.assertEqual(len(res.items), 1)
        self.assertEqual(res.items[0].url, "https://example.com")

        http.TRANSPORT = lambda m, u, h, b, t: (
            200,
            json.dumps({"Heading": "SEO", "RelatedTopics": ["bad", {"Text": "Topic A"}]}).encode(),
        )
        ans = serp_mod.DuckDuckGoInstantAnswer().answer("seo")
        self.assertEqual(ans["related_topics"], ["Topic A"])

        http.TRANSPORT = lambda m, u, h, b, t: (200, b'["not-a-dict"]')
        empty_ans = serp_mod.DuckDuckGoInstantAnswer().answer("seo")
        self.assertEqual(empty_ans["related_topics"], [])

    def test_serper_and_serpapi_handle_non_list_fields_and_bool_positions(self) -> None:
        os.environ["SERPER_API_KEY"] = "test-serper"
        payload = {
            "organic": ["bad", {"position": True, "title": "A", "link": "https://example.com/a"}],
            "peopleAlsoAsk": "not-a-list",
            "relatedSearches": 42,
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        res = serp_mod.Serper().search("seo")
        self.assertEqual(len(res.items), 1)
        self.assertEqual(res.items[0].position, 2)  # fallback to 1-based index
        self.assertEqual(res.extras["people_also_ask"], [])
        self.assertEqual(res.extras["related_searches"], [])

        os.environ["SERPAPI_KEY"] = "test-serpapi"
        sp_payload = {
            "organic_results": [{"position": "bad", "title": "B", "link": "https://example.com/b"}],
            "related_questions": "not-a-list",
            "related_searches": None,
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(sp_payload).encode())
        sp_res = serp_mod.SerpApi().search("seo")
        self.assertEqual(len(sp_res.items), 1)
        self.assertEqual(sp_res.items[0].position, 1)


class TestGscMalformedInput(_ProviderTestBase):
    def test_generative_ai_share_guards_non_finite_values(self) -> None:
        overall = [MetricRow({"page": "/a"}, float("nan"), 100.0, 0.0), MetricRow({"page": "/b"}, 20.0, float("inf"), 0.0)]
        genai = [MetricRow({"page": "/a"}, 5.0, 25.0, 0.0)]
        share = gsc_mod.generative_ai_share(overall, genai)
        self.assertEqual(share["overall_clicks"], 20.0)
        self.assertEqual(share["overall_impressions"], 100.0)
        self.assertEqual(share["click_share"], 0.25)
        self.assertEqual(share["impression_share"], 0.25)

    def test_gsc_search_analytics_and_list_methods_guard_malformed_payloads(self) -> None:
        gsc = gsc_mod.GoogleSearchConsole()
        with self.assertRaises(ValueError):
            gsc.list_sitemaps("")
        with self.assertRaises(ValueError):
            gsc.search_analytics("sc-domain:example.com", "2026-11-01", "2026-11-28", row_limit=0)
        with self.assertRaises(ValueError):
            gsc.search_analytics("sc-domain:example.com", "2026-11-01", "2026-11-28", row_limit=True)

        http.TRANSPORT = lambda m, u, h, b, t: (200, b'["not-a-dict"]')
        self.assertEqual(gsc.list_sites(), [])
        self.assertEqual(gsc.inspect_url("sc-domain:example.com", "https://example.com/"), {})

        payload = {
            "rows": [
                "not-a-dict",
                {
                    "keys": None,
                    "clicks": "NaN",
                    "impressions": True,
                    "ctr": "inf",
                    "position": "bad",
                },
                {
                    "keys": ["seo", "https://example.com/"],
                    "clicks": "12",
                    "impressions": "120",
                    "ctr": "0.1",
                    "position": "4.2",
                },
            ]
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        rows = gsc.search_analytics("sc-domain:example.com", "2026-11-01", "2026-11-28")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].keys, {})
        self.assertEqual(rows[0].clicks, 0.0)
        self.assertEqual(rows[0].impressions, 0.0)
        self.assertEqual(rows[0].ctr, 0.0)
        self.assertIsNone(rows[0].position)
        self.assertEqual(rows[1].clicks, 12.0)
        self.assertEqual(rows[1].position, 4.2)


class TestBacklinksMalformedInput(_ProviderTestBase):
    def test_backlinks_guards_malformed_tasks_items_limit_and_metrics(self) -> None:
        os.environ["DATAFORSEO_LOGIN"] = "u"
        os.environ["DATAFORSEO_PASSWORD"] = "p"
        bl = bl_mod.DataForSeoBacklinks()

        with self.assertRaises(ValueError):
            bl.summary(123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            bl.referring_domains("example.com", limit=True)  # type: ignore[arg-type]

        summary_payload = {
            "status_code": 20000,
            "tasks": [
                "bad-task",
                {
                    "status_code": 20000,
                    "result": [{
                        "backlinks": True,
                        "referring_domains": "NaN",
                        "referring_main_domains": "42",
                        "rank": "inf",
                        "backlinks_spam_score": "bad",
                        "broken_backlinks": 3,
                        "first_seen": "2024-01-01",
                    }],
                },
            ],
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(summary_payload).encode())
        s = bl.summary("example.com")
        self.assertIsNone(s["backlinks"])
        self.assertIsNone(s["referring_domains"])
        self.assertEqual(s["referring_main_domains"], 42)
        self.assertIsNone(s["rank"])
        self.assertIsNone(s["spam_score"])
        self.assertEqual(s["broken_backlinks"], 3)

        rd_payload = {
            "status_code": 20000,
            "tasks": [{
                "status_code": 20000,
                "result": [{
                    "items": [
                        "not-a-dict",
                        {"domain": "ref.example", "rank": "NaN", "backlinks": 10},
                    ]
                }],
            }],
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(rd_payload).encode())
        refs = bl.referring_domains("example.com", limit=10)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["domain"], "ref.example")
        self.assertIsNone(refs[0]["rank"])
        self.assertEqual(refs[0]["backlinks"], 10)


class TestGooglePublicMalformedInput(_ProviderTestBase):
    def test_pagespeed_crux_and_kg_handle_malformed_nested_payloads(self) -> None:
        os.environ["GOOGLE_API_KEY"] = "test-google-key"

        psi_payload = {
            "lighthouseResult": {"categories": {"performance": {"score": "NaN"}}},
            "loadingExperience": {"metrics": {"LCP": "not-a-dict", "CLS": {"percentile": 5, "category": "FAST"}}},
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(psi_payload).encode())
        psi = gp_mod.PageSpeedInsights().run("https://example.com/")
        self.assertIsNone(psi["lab_performance_score"])
        self.assertEqual(psi["field_p75"], {"CLS": 5})
        self.assertEqual(psi["field_category"], {"CLS": "FAST"})

        crux_payload = {
            "record": {
                "key": "not-a-dict",
                "metrics": {
                    "bad": "not-a-dict",
                    "lcp": {"percentiles": "not-a-dict"},
                    "cls": {"percentiles": {"p75": "0.05"}},
                },
            }
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(crux_payload).encode())
        crux = gp_mod.ChromeUXReport().query(url="https://example.com/")
        self.assertEqual(crux["key"], {})
        self.assertEqual(crux["p75"], {"lcp": None, "cls": "0.05"})

        kg_payload = {
            "itemListElement": [
                "not-a-dict",
                {"result": None, "resultScore": "inf"},
                {"result": {"@id": "kg:/m/1", "name": "Acme"}, "resultScore": 12.5},
            ]
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(kg_payload).encode())
        kg = gp_mod.KnowledgeGraph().search("Acme")
        self.assertEqual(len(kg), 2)
        self.assertIsNone(kg[0]["score"])
        self.assertEqual(kg[1]["name"], "Acme")
        self.assertTrue(math.isfinite(kg[1]["score"]))


if __name__ == "__main__":
    unittest.main()
