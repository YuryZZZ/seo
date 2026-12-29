"""Offline tests for the keyword volume providers. All HTTP is faked; nothing touches the network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import base64
import contextlib
import json
import os
import unittest

from search_silo import auth, http
from search_silo.errors import NotConfigured, ProviderError
from search_silo.providers import keyword_volume as kv

KEYS = ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "GOOGLE_ADS_DEVELOPER_TOKEN",
        "GOOGLE_ADS_CUSTOMER_ID", "GOOGLE_ADS_LOGIN_CUSTOMER_ID", "GOOGLE_ADS_API_VERSION"]


@contextlib.contextmanager
def batch_size(constant, size):
    """Force several batches in a test by overriding a module-level batch-size constant."""
    saved = getattr(kv, constant)
    setattr(kv, constant, size)
    try:
        yield
    finally:
        setattr(kv, constant, saved)


class Fake:
    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        for key, resp in self.routes.items():
            if key in url:
                if callable(resp):
                    resp = resp(self.calls[-1])
                status, payload = resp
                return status, json.dumps(payload).encode()
        return 404, b"{}"


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None
        self._ksleep = kv.SLEEP
        self.sleeps = []
        kv.SLEEP = self.sleeps.append
        self._tok = auth.google_access_token
        self.token_calls = []

        def fake_token(scopes):
            self.token_calls.append(list(scopes))
            return "tok"
        auth.google_access_token = fake_token

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        kv.SLEEP = self._ksleep
        auth.google_access_token = self._tok
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def set_dataforseo_env(self):
        os.environ["DATAFORSEO_LOGIN"] = "login@example.test"
        os.environ["DATAFORSEO_PASSWORD"] = "pw"

    def set_google_env(self):
        os.environ["GOOGLE_ADS_DEVELOPER_TOKEN"] = "devtok"
        os.environ["GOOGLE_ADS_CUSTOMER_ID"] = "123-456-7890"


def dfs_response(items):
    """Shape of a DataForSEO live response, per docs.dataforseo.com (status 20000 = success)."""
    return 200, {"version": "0.1.20", "status_code": 20000, "status_message": "Ok.",
                 "tasks_count": 1, "tasks_error": 0,
                 "tasks": [{"id": "x", "status_code": 20000, "status_message": "Ok.",
                            "result_count": len(items), "result": items}]}


def dfs_row(keyword):
    return {"keyword": keyword, "search_volume": 10, "competition": "LOW", "cpc": 1.0,
            "monthly_searches": []}


def ads_row(keyword):
    return {"text": keyword, "keywordMetrics": {"avgMonthlySearches": "10", "competition": "LOW"}}


class TestDataForSeo(Base):
    def test_missing_env_raises_with_zero_http_calls(self):
        with self.assertRaises(NotConfigured) as cm:
            kv.DataForSeoKeywords().volumes(["loft conversion"])
        self.assertEqual(cm.exception.missing, ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"])
        self.assertEqual(self.fake.calls, [])

    def test_normalises_realistic_response(self):
        self.set_dataforseo_env()
        item = {"keyword": "loft conversion london", "spell": None, "location_code": 2826,
                "language_code": "en", "search_partners": False, "competition": "HIGH",
                "competition_index": 71, "search_volume": 1900, "low_top_of_page_bid": 2.1,
                "high_top_of_page_bid": 6.4, "cpc": 4.25,
                "monthly_searches": [{"year": 2026, "month": 11, "search_volume": 2400},
                                     {"year": 2026, "month": 12, "search_volume": None},
                                     {"year": 2026, "month": 10, "search_volume": 1600}]}
        self.fake.routes["api.dataforseo.com"] = dfs_response([item])
        out = kv.DataForSeoKeywords().volumes(["Loft Conversion London", "unknown term"], country="gb")
        self.assertEqual(out, [{"keyword": "loft conversion london", "avg_monthly_searches": 1900,
                                "competition": "HIGH", "cpc": 4.25,
                                "monthly": [{"year": 2026, "month": 11, "searches": 2400},
                                            {"year": 2026, "month": 10, "searches": 1600}],
                                "source": "dataforseo_keywords"}])
        body = self.fake.calls[0]["body"]
        self.assertEqual(body, [{"keywords": ["Loft Conversion London", "unknown term"],
                                 "location_code": 2826, "language_code": "en"}])

    def test_basic_auth_header(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = dfs_response([])
        kv.DataForSeoKeywords().volumes(["a"])
        expected = "Basic " + base64.b64encode(b"login@example.test:pw").decode()
        self.assertEqual(self.fake.calls[0]["headers"]["Authorization"], expected)
        self.assertEqual(self.fake.calls[0]["method"], "POST")
        self.assertIn("/v3/keywords_data/google_ads/search_volume/live", self.fake.calls[0]["url"])

    def test_batches_at_1000_keywords(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = dfs_response([])
        kws = [f"keyword {i}" for i in range(2001)]
        kv.DataForSeoKeywords().volumes(kws)
        sizes = [len(c["body"][0]["keywords"]) for c in self.fake.calls]
        self.assertEqual(sizes, [1000, 1000, 1])
        sent = [k for c in self.fake.calls for k in c["body"][0]["keywords"]]
        self.assertEqual(sent, kws)

    def test_unmapped_country_and_language_raise_value_error(self):
        self.set_dataforseo_env()
        p = kv.DataForSeoKeywords()
        with self.assertRaises(ValueError):
            p.volumes(["a"], country="xx")
        with self.assertRaises(ValueError):
            p.volumes(["a"], language="it")
        self.assertEqual(self.fake.calls, [])

    def test_keyword_missing_from_response_is_absent(self):
        self.set_dataforseo_env()
        item = {"keyword": "loft conversion", "search_volume": 880, "competition": "LOW",
                "cpc": 1.5, "monthly_searches": []}
        self.fake.routes["api.dataforseo.com"] = dfs_response([item])
        out = kv.DataForSeoKeywords().volumes(["loft conversion", "never returned"])
        self.assertEqual([r["keyword"] for r in out], ["loft conversion"])

    def test_task_level_error_raises(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = (200, {"status_code": 20000, "tasks": [
            {"status_code": 40501, "status_message": "Invalid Field", "result": None}]})
        with self.assertRaises(ProviderError):
            kv.DataForSeoKeywords().volumes(["a"])

    def test_pacing_called_batches_minus_one_times_with_class_interval(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = dfs_response([])
        with batch_size("DATAFORSEO_MAX_KEYWORDS", 2):
            result = kv.DataForSeoKeywords().volumes_detailed([f"k{i}" for i in range(5)])
        self.assertEqual(result["batches"], 3)
        self.assertEqual(kv.DataForSeoKeywords.min_seconds_between_batches, 5.0)
        self.assertEqual(self.sleeps, [5.0, 5.0])

    def test_middle_batch_failure_keeps_other_rows(self):
        self.set_dataforseo_env()

        def respond(call):
            kws = call["body"][0]["keywords"]
            if "k2" in kws:
                return 500, {"status_message": "boom"}
            return dfs_response([dfs_row(k) for k in kws])
        self.fake.routes["api.dataforseo.com"] = respond
        with batch_size("DATAFORSEO_MAX_KEYWORDS", 2):
            result = kv.DataForSeoKeywords().volumes_detailed([f"k{i}" for i in range(5)])
            partial = kv.DataForSeoKeywords().volumes([f"k{i}" for i in range(5)])
        self.assertEqual([r["keyword"] for r in result["rows"]], ["k0", "k1", "k4"])
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["failed_batches"]), 1)
        failed = result["failed_batches"][0]
        self.assertEqual((failed["batch"], failed["keywords"]), (2, 2))
        self.assertIn("500", failed["error"])
        self.assertEqual([r["keyword"] for r in partial], ["k0", "k1", "k4"])
        self.assertEqual(self.sleeps[:2], [5.0, 5.0])

    def test_all_batches_failing_raises_from_volumes_but_not_from_detailed(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = (500, {"status_message": "boom"})
        with batch_size("DATAFORSEO_MAX_KEYWORDS", 2):
            with self.assertRaises(ProviderError) as cm:
                kv.DataForSeoKeywords().volumes([f"k{i}" for i in range(5)])
            self.assertIn("500", str(cm.exception))
            result = kv.DataForSeoKeywords().volumes_detailed([f"k{i}" for i in range(5)])
        self.assertEqual(result["rows"], [])
        self.assertFalse(result["complete"])
        self.assertEqual([f["batch"] for f in result["failed_batches"]], [1, 2, 3])

    def test_single_batch_is_complete_with_no_pacing(self):
        self.set_dataforseo_env()
        self.fake.routes["api.dataforseo.com"] = dfs_response([dfs_row("a")])
        result = kv.DataForSeoKeywords().volumes_detailed(["a", "b"])
        self.assertEqual(result["batches"], 1)
        self.assertEqual(result["failed_batches"], [])
        self.assertTrue(result["complete"])
        self.assertEqual(self.sleeps, [])

    def test_detailed_validation_errors_raise_before_any_request(self):
        with self.assertRaises(NotConfigured):
            kv.DataForSeoKeywords().volumes_detailed(["a"])
        self.set_dataforseo_env()
        with self.assertRaises(ValueError):
            kv.DataForSeoKeywords().volumes_detailed(["a"], country="xx")
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.sleeps, [])


class TestGoogleAdsKeywordPlanner(Base):
    def test_missing_env_raises_with_zero_http_calls_and_no_token(self):
        with self.assertRaises(NotConfigured) as cm:
            kv.GoogleAdsKeywordPlanner().volumes(["loft conversion"])
        self.assertEqual(cm.exception.missing, ["GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID"])
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.token_calls, [])

    def test_normalises_realistic_response(self):
        self.set_google_env()
        result = {"text": "loft conversion london", "closeVariants": ["loft conversions london"],
                  "keywordMetrics": {
                      "avgMonthlySearches": "1900",
                      "monthlySearchVolumes": [
                          {"year": 2026, "month": "NOVEMBER", "monthlySearches": "2400"},
                          {"year": 2026, "month": "OCTOBER", "monthlySearches": "1600"}],
                      "competition": "HIGH", "competitionIndex": 71,
                      "lowTopOfPageBidMicros": "2100000", "highTopOfPageBidMicros": "6400000",
                      "averageCpcMicros": "4250000"}}
        self.fake.routes["googleads.googleapis.com"] = (200, {"results": [result]})
        out = kv.GoogleAdsKeywordPlanner().volumes(["loft conversion london"], country="gb")
        self.assertEqual(out, [{"keyword": "loft conversion london", "avg_monthly_searches": 1900,
                                "competition": "HIGH", "cpc": 4.25,
                                "monthly": [{"year": 2026, "month": 11, "searches": 2400},
                                            {"year": 2026, "month": 10, "searches": 1600}],
                                "source": "google_ads_keyword_planner"}])
        body = self.fake.calls[0]["body"]
        self.assertEqual(body["geoTargetConstants"], ["geoTargetConstants/2826"])
        self.assertEqual(body["language"], "languageConstants/1000")
        self.assertEqual(body["historicalMetricsOptions"], {"includeAverageCpc": True})

    def test_auth_headers_and_url(self):
        self.set_google_env()
        os.environ["GOOGLE_ADS_LOGIN_CUSTOMER_ID"] = "111-222-3333"
        self.fake.routes["googleads.googleapis.com"] = (200, {"results": []})
        kv.GoogleAdsKeywordPlanner().volumes(["a"])
        call = self.fake.calls[0]
        self.assertEqual(self.token_calls, [["https://www.googleapis.com/auth/adwords"]])
        self.assertEqual(call["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(call["headers"]["developer-token"], "devtok")
        self.assertEqual(call["headers"]["login-customer-id"], "1112223333")
        self.assertEqual(call["url"], "https://googleads.googleapis.com/v26/customers/1234567890:"
                                      "generateKeywordHistoricalMetrics")

    def test_login_customer_header_omitted_when_unset(self):
        self.set_google_env()
        self.fake.routes["googleads.googleapis.com"] = (200, {})
        kv.GoogleAdsKeywordPlanner().volumes(["a"])
        self.assertNotIn("login-customer-id", self.fake.calls[0]["headers"])

    def test_api_version_from_env(self):
        self.set_google_env()
        os.environ["GOOGLE_ADS_API_VERSION"] = "v25"
        self.fake.routes["googleads.googleapis.com"] = (200, {})
        kv.GoogleAdsKeywordPlanner().volumes(["a"])
        self.assertIn("/v25/customers/", self.fake.calls[0]["url"])

    def test_batches_at_10000_keywords(self):
        self.set_google_env()
        self.fake.routes["googleads.googleapis.com"] = (200, {})
        kws = [f"keyword {i}" for i in range(10001)]
        kv.GoogleAdsKeywordPlanner().volumes(kws)
        sizes = [len(c["body"]["keywords"]) for c in self.fake.calls]
        self.assertEqual(sizes, [10000, 1])

    def test_unmapped_country_and_language_raise_value_error(self):
        self.set_google_env()
        p = kv.GoogleAdsKeywordPlanner()
        with self.assertRaises(ValueError):
            p.volumes(["a"], country="zz")
        with self.assertRaises(ValueError):
            p.volumes(["a"], language="ja")
        self.assertEqual(self.fake.calls, [])

    def test_keyword_missing_from_response_is_absent(self):
        self.set_google_env()
        result = {"text": "loft conversion", "keywordMetrics": {"avgMonthlySearches": "880",
                                                                "competition": "LOW"}}
        self.fake.routes["googleads.googleapis.com"] = (200, {"results": [result]})
        out = kv.GoogleAdsKeywordPlanner().volumes(["loft conversion", "never returned"])
        self.assertEqual([r["keyword"] for r in out], ["loft conversion"])
        self.assertIsNone(out[0]["cpc"])
        self.assertEqual(out[0]["monthly"], [])

    def test_pacing_called_batches_minus_one_times_with_class_interval(self):
        self.set_google_env()
        self.fake.routes["googleads.googleapis.com"] = (200, {"results": []})
        with batch_size("GOOGLE_ADS_MAX_KEYWORDS", 2):
            result = kv.GoogleAdsKeywordPlanner().volumes_detailed([f"k{i}" for i in range(5)])
        self.assertEqual(result["batches"], 3)
        self.assertEqual(kv.GoogleAdsKeywordPlanner.min_seconds_between_batches, 1.0)
        self.assertEqual(self.sleeps, [1.0, 1.0])

    def test_middle_batch_failure_keeps_other_rows(self):
        self.set_google_env()

        def respond(call):
            kws = call["body"]["keywords"]
            if "k2" in kws:
                return 500, {"error": {"message": "boom"}}
            return 200, {"results": [ads_row(k) for k in kws]}
        self.fake.routes["googleads.googleapis.com"] = respond
        with batch_size("GOOGLE_ADS_MAX_KEYWORDS", 2):
            result = kv.GoogleAdsKeywordPlanner().volumes_detailed([f"k{i}" for i in range(5)])
        self.assertEqual([r["keyword"] for r in result["rows"]], ["k0", "k1", "k4"])
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["failed_batches"]), 1)
        failed = result["failed_batches"][0]
        self.assertEqual((failed["batch"], failed["keywords"]), (2, 2))
        self.assertIn("500", failed["error"])
        self.assertEqual(self.sleeps, [1.0, 1.0])

    def test_all_batches_failing_raises_from_volumes_but_not_from_detailed(self):
        self.set_google_env()
        self.fake.routes["googleads.googleapis.com"] = (500, {"error": {"message": "boom"}})
        with batch_size("GOOGLE_ADS_MAX_KEYWORDS", 2):
            with self.assertRaises(ProviderError):
                kv.GoogleAdsKeywordPlanner().volumes([f"k{i}" for i in range(5)])
            result = kv.GoogleAdsKeywordPlanner().volumes_detailed([f"k{i}" for i in range(5)])
        self.assertEqual(result["rows"], [])
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["failed_batches"]), 3)

    def test_single_batch_is_complete_with_no_pacing(self):
        self.set_google_env()
        self.fake.routes["googleads.googleapis.com"] = (200, {"results": [ads_row("a")]})
        result = kv.GoogleAdsKeywordPlanner().volumes_detailed(["a"])
        self.assertEqual(result["batches"], 1)
        self.assertEqual(result["failed_batches"], [])
        self.assertTrue(result["complete"])
        self.assertEqual(self.sleeps, [])

    def test_detailed_validation_errors_raise_before_any_request(self):
        with self.assertRaises(NotConfigured):
            kv.GoogleAdsKeywordPlanner().volumes_detailed(["a"])
        self.set_google_env()
        with self.assertRaises(ValueError):
            kv.GoogleAdsKeywordPlanner().volumes_detailed(["a"], language="ja")
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.token_calls, [])
        self.assertEqual(self.sleeps, [])


class TestMappings(unittest.TestCase):
    def test_required_country_and_language_coverage(self):
        for c in ["gb", "us", "ie", "au", "ca", "de", "fr", "es"]:
            self.assertIn(c, kv.GEO_IDS)
        for lang in ["en", "de", "fr", "es"]:
            self.assertIn(lang, kv.LANGUAGE_IDS)

    def test_provider_attributes(self):
        d, g = kv.DataForSeoKeywords(), kv.GoogleAdsKeywordPlanner()
        self.assertEqual((d.name, d.kind, d.capabilities), ("dataforseo_keywords", "keyword_volume", ["search_volume"]))
        self.assertEqual((g.name, g.kind, g.capabilities), ("google_ads_keyword_planner", "keyword_volume", ["search_volume"]))


if __name__ == "__main__":
    unittest.main()
