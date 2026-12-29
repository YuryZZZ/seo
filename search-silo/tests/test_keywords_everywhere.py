"""Offline tests for the Keywords Everywhere keyword-volume provider."""
from __future__ import annotations

import json
import os
import unittest

os.environ.setdefault("SEARCH_SILO_ENV_FILE", os.devnull)

from search_silo import http
from search_silo.errors import NotConfigured
from search_silo.providers.keyword_volume import KeywordsEverywhere
from search_silo.registry import Registry


class _Fake:
    def __init__(self, status: int = 200, payload: dict | None = None):
        self.calls: list[dict] = []
        self.status = status
        self.payload = payload or {}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        return self.status, json.dumps(self.payload).encode("utf-8")


class TestKeywordsEverywhere(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop("KEYWORDS_EVERYWHERE_API_KEY", None)
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.SLEEP = lambda _s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        if self.saved is not None:
            os.environ["KEYWORDS_EVERYWHERE_API_KEY"] = self.saved
        else:
            os.environ.pop("KEYWORDS_EVERYWHERE_API_KEY", None)

    def test_missing_key_raises_not_configured(self):
        with self.assertRaises(NotConfigured):
            KeywordsEverywhere().volumes(["construction adjudication"])

    def test_volumes_normalises_response_and_registers_in_volume_provider(self):
        os.environ["KEYWORDS_EVERYWHERE_API_KEY"] = "test-ke-key"
        fake = _Fake(
            payload={
                "data": [
                    {
                        "keyword": "construction adjudication uk",
                        "vol": 880,
                        "cpc": {"currency": "£", "value": "6.45"},
                        "competition": 0.42,
                        "trend": [{"month": "January", "year": 2026, "value": 900}],
                    }
                ],
                "credits": 9999,
            }
        )
        http.TRANSPORT = fake
        reg = Registry()
        prov = reg.volume_provider()
        self.assertIsNotNone(prov)
        self.assertEqual(prov.name, "keywords_everywhere")
        rows = prov.volumes(["construction adjudication uk"], country="gb")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["avg_monthly_searches"], 880)
        self.assertEqual(rows[0]["cpc"], 6.45)
        self.assertEqual(rows[0]["competition"], 0.42)
        self.assertEqual(rows[0]["source"], "keywords_everywhere")
        self.assertEqual(rows[0]["monthly"], [{"year": 2026, "month": 1, "searches": 900}])
        self.assertEqual(fake.calls[0]["headers"]["Authorization"], "Bearer test-ke-key")
        self.assertIn(b"country=gb", fake.calls[0]["body"])
        self.assertIn(b"currency=gbp", fake.calls[0]["body"])


if __name__ == "__main__":
    unittest.main()
