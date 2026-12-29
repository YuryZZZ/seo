"""Offline tests for the DataForSEO backlinks provider. All HTTP is faked; no network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import base64
import json
import os
import unittest

from search_silo import http
from search_silo.errors import NotConfigured, ProviderError
from search_silo.providers.backlinks import DataForSeoBacklinks

KEYS = ["DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"]

SUMMARY_ROW = {
    "target": "red.example", "first_seen": "2019-03-04 10:11:12 +00:00", "lost_date": None,
    "rank": 412, "backlinks": 1830, "backlinks_spam_score": 7, "crawled_pages": 55,
    "broken_backlinks": 12, "broken_pages": 3, "referring_domains": 96,
    "referring_main_domains": 88, "referring_pages": 410, "internal_links_count": 900,
}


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


def envelope(result, task_status=20000, top_status=20000, task_message="Ok."):
    return (200, {"version": "0.1.20", "status_code": top_status, "status_message": "Ok.",
                  "tasks_count": 1, "tasks_error": 0 if task_status == 20000 else 1,
                  "tasks": [{"id": "01-abc", "status_code": task_status,
                             "status_message": task_message, "result_count": len(result or []),
                             "result": result}]})


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        self.fake = Fake()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def configure(self):
        os.environ["DATAFORSEO_LOGIN"] = "test-login"
        os.environ["DATAFORSEO_PASSWORD"] = "test-password"


class TestDataForSeoBacklinks(Base):
    def test_missing_env_raises_not_configured_with_no_http(self):
        p = DataForSeoBacklinks()
        with self.assertRaises(NotConfigured) as ctx:
            p.summary("red.example")
        self.assertEqual(ctx.exception.missing, KEYS)
        with self.assertRaises(NotConfigured):
            p.summaries(["red.example"])
        with self.assertRaises(NotConfigured):
            p.referring_domains("red.example")
        self.assertEqual(self.fake.calls, [])

    def test_summary_normalises_realistic_response(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = envelope([SUMMARY_ROW])
        out = DataForSeoBacklinks().summary("red.example")
        self.assertEqual(out, {
            "domain": "red.example", "backlinks": 1830, "referring_domains": 96,
            "referring_main_domains": 88, "rank": 412, "spam_score": 7,
            "broken_backlinks": 12, "first_seen": "2019-03-04 10:11:12 +00:00",
            "source": "dataforseo_backlinks",
        })
        call = self.fake.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], "https://api.dataforseo.com/v3/backlinks/summary/live")

    def test_basic_auth_header(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = envelope([SUMMARY_ROW])
        DataForSeoBacklinks().summary("red.example")
        expected = "Basic " + base64.b64encode(b"test-login:test-password").decode()
        self.assertEqual(self.fake.calls[0]["headers"]["Authorization"], expected)

    def test_request_body_is_json_array_with_target(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = envelope([SUMMARY_ROW])
        DataForSeoBacklinks().summary("red.example")
        body = self.fake.calls[0]["body"]
        self.assertIsInstance(body, list)
        self.assertEqual(body, [{"target": "red.example"}])

    def test_task_status_not_20000_raises_provider_error(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = envelope(
            None, task_status=40501, task_message="Invalid Field: target.")
        with self.assertRaises(ProviderError) as ctx:
            DataForSeoBacklinks().summary("red.example")
        self.assertIn("40501", str(ctx.exception))
        self.assertIn("Invalid Field", str(ctx.exception))

    def test_top_level_status_not_20000_raises_provider_error(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = (200, {
            "status_code": 40200, "status_message": "Payment Required.", "tasks": []})
        with self.assertRaises(ProviderError) as ctx:
            DataForSeoBacklinks().summary("red.example")
        self.assertIn("Payment Required", str(ctx.exception))

    def test_empty_result_returns_none_fields(self):
        self.configure()
        self.fake.routes["backlinks/summary/live"] = envelope([])
        out = DataForSeoBacklinks().summary("new.example")
        self.assertEqual(out["domain"], "new.example")
        self.assertEqual(out["source"], "dataforseo_backlinks")
        for key in ["backlinks", "referring_domains", "referring_main_domains", "rank",
                    "spam_score", "broken_backlinks", "first_seen"]:
            self.assertIsNone(out[key], key)

    def test_referring_domains_normalises_and_respects_limit(self):
        self.configure()
        items = [
            {"type": "backlinks_referring_domain", "domain": "a.example", "rank": 300,
             "backlinks": 40, "first_seen": "2024-01-01 00:00:00 +00:00", "lost_date": None,
             "backlinks_spam_score": 1},
            {"type": "backlinks_referring_domain", "domain": "b.example", "rank": 250,
             "backlinks": 12, "first_seen": "2023-05-05 00:00:00 +00:00", "lost_date": None},
            {"type": "backlinks_referring_domain", "domain": "c.example", "rank": 100,
             "backlinks": 2, "first_seen": "2022-02-02 00:00:00 +00:00", "lost_date": None},
        ]
        self.fake.routes["backlinks/referring_domains/live"] = envelope(
            [{"target": "red.example", "total_count": 3, "items_count": 3, "items": items}])
        out = DataForSeoBacklinks().referring_domains("red.example", limit=2)
        self.assertEqual(out, [
            {"domain": "a.example", "rank": 300, "backlinks": 40, "first_seen": "2024-01-01 00:00:00 +00:00"},
            {"domain": "b.example", "rank": 250, "backlinks": 12, "first_seen": "2023-05-05 00:00:00 +00:00"},
        ])
        call = self.fake.calls[0]
        self.assertEqual(call["url"], "https://api.dataforseo.com/v3/backlinks/referring_domains/live")
        self.assertEqual(call["body"], [{"target": "red.example", "limit": 2}])

    def test_referring_domains_empty_returns_list(self):
        self.configure()
        self.fake.routes["backlinks/referring_domains/live"] = envelope(
            [{"target": "new.example", "total_count": 0, "items_count": 0, "items": []}])
        self.assertEqual(DataForSeoBacklinks().referring_domains("new.example"), [])
        self.fake.routes["backlinks/referring_domains/live"] = envelope([])
        self.assertEqual(DataForSeoBacklinks().referring_domains("new.example"), [])

    def test_summaries_collects_failures_without_raising(self):
        self.configure()

        def handler(call):
            target = call["body"][0]["target"]
            if target == "bad.example":
                return envelope(None, task_status=40501, task_message="Invalid Field: target.")
            return envelope([dict(SUMMARY_ROW, target=target, backlinks=5)])

        self.fake.routes["backlinks/summary/live"] = handler
        out = DataForSeoBacklinks().summaries(["good.example", "bad.example", "other.example"])
        self.assertEqual([r["domain"] for r in out["results"]], ["good.example", "other.example"])
        self.assertEqual(out["results"][0]["backlinks"], 5)
        self.assertEqual(len(out["failed"]), 1)
        self.assertEqual(out["failed"][0]["domain"], "bad.example")
        self.assertIn("40501", out["failed"][0]["error"])
        self.assertEqual(len(self.fake.calls), 3)


if __name__ == "__main__":
    unittest.main()
