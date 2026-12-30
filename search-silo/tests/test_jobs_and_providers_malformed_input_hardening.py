"""Offline malformed-input hardening tests for jobs.py, bing.py, serp_features.py, and keyword_volume.py (TASK-176)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import math
import os
import shutil
import tempfile
import unittest

from search_silo import http, jobs
from search_silo.providers import bing as bing_mod
from search_silo.providers import keyword_volume as kv_mod
from search_silo.providers.serp_features import SerpApiFeatures
from search_silo.store import Store


class TestJobsMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_norm_domain_handles_malformed_ipv6_and_non_strings(self) -> None:
        for bad in ("http://[::1", "https://[bad::host]/x", "", "   ", None, 123, []):
            self.assertEqual(jobs._norm_domain(bad), "")  # type: ignore[arg-type]
        self.assertEqual(jobs._norm_domain("https://www.Example.COM/path"), "example.com")

    def test_poll_queue_rejects_malformed_only_domain_cleanly(self) -> None:
        cfg = {
            "db": os.path.join(self.tmp, "silo.db"),
            "briefs_dir": os.path.join(self.tmp, "briefs"),
            "sites": [{"domain": "example.com"}],
        }
        with self.assertRaises(ValueError) as ctx:
            jobs.poll_queue(cfg, only_domain="http://[::1")
        self.assertIn("no site with domain", str(ctx.exception))

    def test_keywords_guards_malformed_top_and_non_string_entries(self) -> None:
        store = Store(os.path.join(self.tmp, "silo.db"), site_domain="example.com")
        self.addCleanup(store.close)
        for bad_top in ("abc", True, False, float("nan"), float("inf"), -10, None, {}):
            site = {
                "domain": "example.com",
                "keywords": ["  Alpha ", None, 42, "alpha", "Beta"],
                "use_search_console_queries": bad_top,
                "search_console_site": "sc-domain:example.com",
            }
            self.assertEqual(jobs._keywords(site, store), ["Alpha", "Beta"])


class TestBingAndIndexNowMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.saved_env = {
            k: os.environ.pop(k, None)
            for k in ("BING_WEBMASTER_API_KEY", "INDEXNOW_KEY")
        }
        self.orig_transport = http.TRANSPORT
        self.orig_sleep = http.SLEEP
        self.orig_token_source = bing_mod.TOKEN_SOURCE
        http.SLEEP = lambda _s: None
        bing_mod.TOKEN_SOURCE = None

    def tearDown(self) -> None:
        http.TRANSPORT = self.orig_transport
        http.SLEEP = self.orig_sleep
        bing_mod.TOKEN_SOURCE = self.orig_token_source
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_bing_date_handles_overflow_timestamps(self) -> None:
        huge = "/Date(99999999999999999999)/"
        self.assertEqual(bing_mod._date(huge), huge)
        self.assertEqual(bing_mod._date("/Date(1704067200000)/"), "2024-01-01")
        self.assertEqual(bing_mod._date(None), "")

    def test_bing_webmaster_rows_guard_non_finite_and_non_dict_entries(self) -> None:
        os.environ["BING_WEBMASTER_API_KEY"] = "test-bing-key"
        payload = {
            "d": [
                "not-a-dict",
                {
                    "Query": "seo audit",
                    "Date": "/Date(99999999999999999999)/",
                    "Impressions": "not-a-number",
                    "Clicks": True,
                    "AvgImpressionPosition": "NaN",
                },
                {
                    "Query": "geo audit",
                    "Date": "/Date(1704067200000)/",
                    "Impressions": "200",
                    "Clicks": "10",
                    "AvgImpressionPosition": "inf",
                },
            ]
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        bwt = bing_mod.BingWebmaster()
        q_rows = bwt.query_stats("https://example.com/")
        self.assertEqual(len(q_rows), 2)
        self.assertEqual(q_rows[0].impressions, 0.0)
        self.assertEqual(q_rows[0].clicks, 0.0)
        self.assertEqual(q_rows[0].ctr, 0.0)
        self.assertIsNone(q_rows[0].position)
        self.assertEqual(q_rows[1].impressions, 200.0)
        self.assertEqual(q_rows[1].clicks, 10.0)
        self.assertAlmostEqual(q_rows[1].ctr, 0.05)
        self.assertIsNone(q_rows[1].position)

        rt_rows = bwt.rank_and_traffic("https://example.com/")
        self.assertEqual(len(rt_rows), 2)
        self.assertTrue(all(math.isfinite(r.ctr) for r in rt_rows))

    def test_indexnow_rejects_malformed_ipv6_non_http_and_non_string_urls(self) -> None:
        os.environ["INDEXNOW_KEY"] = "test-indexnow-key"
        called = []
        http.TRANSPORT = lambda m, u, h, b, t: (called.append(u) or (200, b"{}"))
        idx = bing_mod.IndexNow()
        for bad_urls in (
            ["http://[::1/page"],
            ["https://example.com/a", "http://[::1/b"],
            ["not-a-url"],
            ["ftp://example.com/file"],
            [None],
        ):
            with self.assertRaises(ValueError):
                idx.submit(bad_urls)  # type: ignore[arg-type]
        self.assertEqual(called, [])


class TestSerpFeaturesMalformedInputHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.saved_key = os.environ.pop("SERPAPI_KEY", None)
        self.orig_transport = http.TRANSPORT
        self.orig_sleep = http.SLEEP
        http.SLEEP = lambda _s: None

    def tearDown(self) -> None:
        http.TRANSPORT = self.orig_transport
        http.SLEEP = self.orig_sleep
        os.environ.pop("SERPAPI_KEY", None)
        if self.saved_key is not None:
            os.environ["SERPAPI_KEY"] = self.saved_key

    def test_features_guards_malformed_ipv6_urls_and_bad_positions(self) -> None:
        os.environ["SERPAPI_KEY"] = "test-serpapi-key"
        payload = {
            "ai_overview": {
                "text_blocks": [{"snippet": "summary"}],
                "references": [
                    "bad-ref",
                    {"link": "http://[::1/broken"},
                    {"link": "https://example.com/guide"},
                ],
            },
            "answer_box": {"link": "http://[::1/snippet"},
            "related_questions": "not-a-list",
            "organic_results": [
                "not-a-dict",
                {"link": "http://[::1/organic", "position": 1},
                {"link": "https://example.com/page", "position": True},
            ],
        }
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps(payload).encode())
        feat = SerpApiFeatures().features("seo", own_domain="example.com")
        self.assertTrue(feat["ai_overview"]["present"])
        self.assertEqual(feat["ai_overview"]["cited_domains"], ["example.com"])
        self.assertTrue(feat["ai_overview"]["own_cited"])
        self.assertIsNone(feat["featured_snippet"]["domain"])
        self.assertFalse(feat["featured_snippet"]["own"])
        # True is rejected as a position -> falls back to 1-based index 3
        self.assertEqual(feat["organic_own_position"], 3)

        # Malformed own_domain does not raise ValueError
        feat_bad_own = SerpApiFeatures().features("seo", own_domain="http://[::1")
        self.assertIsNone(feat_bad_own["ai_overview"]["own_cited"])
        self.assertIsNone(feat_bad_own["organic_own_position"])

    def test_safe_pos_rejects_bool_nan_inf(self) -> None:
        from search_silo.providers import serp_features as sf_mod

        self.assertEqual(sf_mod._safe_pos(True, 7), 7)
        self.assertEqual(sf_mod._safe_pos(float("nan"), 7), 7)
        self.assertEqual(sf_mod._safe_pos(float("inf"), 7), 7)
        self.assertEqual(sf_mod._safe_pos("bad", 7), 7)
        self.assertEqual(sf_mod._safe_pos("4", 7), 4)


class TestKeywordVolumeMalformedInputHardening(unittest.TestCase):
    def test_scalar_helpers_reject_bool_nan_inf_and_invalid_months(self) -> None:
        for bad in (None, "", True, False, "N/A", float("nan"), float("inf"), float("-inf"), {}):
            self.assertIsNone(kv_mod._int_or_none(bad))
            self.assertIsNone(kv_mod._float_or_none(bad))
        self.assertEqual(kv_mod._int_or_none("1200"), 1200)
        self.assertAlmostEqual(kv_mod._float_or_none("2.75") or 0.0, 2.75)

        for bad_month in (None, True, False, 0, 13, -1, "13", "NOT_A_MONTH"):
            self.assertIsNone(kv_mod._month(bad_month))
        self.assertEqual(kv_mod._month("MARCH"), 3)
        self.assertEqual(kv_mod._month("12"), 12)

    def test_dataforseo_normalise_handles_malformed_numbers_and_rows(self) -> None:
        dfs = kv_mod.DataForSeoKeywords()
        row = dfs._normalise({
            "keyword": "construction adjudication",
            "search_volume": "bad",
            "cpc": "NaN",
            "monthly_searches": [
                "bad-entry",
                {"year": "bad", "month": 1, "search_volume": 100},
                {"year": 2026, "month": 13, "search_volume": 100},
                {"year": 2026, "month": True, "search_volume": 100},
                {"year": 2026, "month": 6, "search_volume": "250"},
            ],
        })
        self.assertIsNone(row["avg_monthly_searches"])
        self.assertIsNone(row["cpc"])
        self.assertEqual(row["monthly"], [{"year": 2026, "month": 6, "searches": 250}])

    def test_google_ads_normalise_handles_malformed_metrics(self) -> None:
        gads = kv_mod.GoogleAdsKeywordPlanner()
        row = gads._normalise({
            "text": "quantity surveyor uk",
            "keywordMetrics": {
                "avgMonthlySearches": "not-an-int",
                "averageCpcMicros": True,
                "competition": "UNSPECIFIED",
                "monthlySearchVolumes": [
                    "not-a-dict",
                    {"year": "oops", "month": "JANUARY", "monthlySearches": "100"},
                    {"year": "2026", "month": "FEBRUARY", "monthlySearches": "320"},
                ],
            },
        })
        self.assertIsNone(row["avg_monthly_searches"])
        self.assertIsNone(row["cpc"])
        self.assertIsNone(row["competition"])
        self.assertEqual(row["monthly"], [{"year": 2026, "month": 2, "searches": 320}])

    def test_keywords_everywhere_normalise_rejects_non_finite_and_bool_cpc(self) -> None:
        ke = kv_mod.KeywordsEverywhere()
        row_bool = ke._normalise({"keyword": "k1", "vol": "bad", "cpc": True, "trend": "bad"})
        self.assertIsNone(row_bool["cpc"])
        self.assertIsNone(row_bool["avg_monthly_searches"])
        self.assertEqual(row_bool["monthly"], [])

        row_nan = ke._normalise({"keyword": "k2", "vol": "500", "cpc": {"value": "inf"}, "trend": [{"year": 2026, "month": "APRIL", "value": "50"}]})
        self.assertIsNone(row_nan["cpc"])
        self.assertEqual(row_nan["avg_monthly_searches"], 500)
        self.assertEqual(row_nan["monthly"], [{"year": 2026, "month": 4, "searches": 50}])


if __name__ == "__main__":
    unittest.main()
