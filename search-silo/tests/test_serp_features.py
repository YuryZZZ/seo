"""Offline tests for SerpApiFeatures. All HTTP is faked; nothing here touches the network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import unittest
import urllib.parse

from search_silo import http
from search_silo.errors import NotConfigured
from search_silo.providers.serp_features import SerpApiFeatures


class Fake:
    """Routes by the `engine` query parameter (exact match), records every URL."""

    def __init__(self):
        self.urls: list[str] = []
        self.routes: dict[str, object] = {}

    def __call__(self, method, url, headers, body, timeout):
        self.urls.append(url)
        engine = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("engine", [""])[0]
        resp = self.routes.get(engine)
        if resp is None:
            return 404, b"{}"
        if callable(resp):
            resp = resp(url)
        status, payload = resp
        return status, json.dumps(payload).encode()

    def query(self, i: int) -> dict[str, list[str]]:
        return urllib.parse.parse_qs(urllib.parse.urlparse(self.urls[i]).query)


class Base(unittest.TestCase):
    def setUp(self):
        self._saved_key = os.environ.pop("SERPAPI_KEY", None)
        self.fake = Fake()
        self._t, self._s = http.TRANSPORT, http.SLEEP
        http.TRANSPORT, http.SLEEP = self.fake, lambda s: None

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        os.environ.pop("SERPAPI_KEY", None)
        if self._saved_key is not None:
            os.environ["SERPAPI_KEY"] = self._saved_key

    def provider(self) -> SerpApiFeatures:
        os.environ["SERPAPI_KEY"] = "test-key"
        return SerpApiFeatures()


AI_INLINE = {"ai_overview": {
    "text_blocks": [{"type": "paragraph", "snippet": "Loft conversions cost...", "reference_indexes": [0, 1, 2]}],
    "references": [
        {"title": "A", "link": "https://www.acme.example/loft-cost", "source": "Acme", "index": 0},
        {"title": "B", "link": "https://other.example/guide", "source": "Other", "index": 1},
        {"title": "C", "link": "https://acme.example/loft-cost", "source": "Acme", "index": 2},
        {"title": "D", "link": "https://third.example/x", "source": "Third", "index": 3},
    ]}}


class TestConfig(Base):
    def test_missing_key_raises_with_zero_http_calls(self):
        with self.assertRaises(NotConfigured):
            SerpApiFeatures().features("loft conversion london")
        self.assertEqual(self.fake.urls, [])

    def test_declared_metadata(self):
        p = SerpApiFeatures()
        self.assertEqual((p.name, p.kind, p.required_env), ("serpapi_features", "serp_features", ["SERPAPI_KEY"]))
        self.assertEqual(p.capabilities, ["ai_overview", "featured_snippet", "people_also_ask", "local_pack",
                                          "knowledge_graph", "top_stories", "videos", "shopping"])


class TestAiOverview(Base):
    def test_inline_ai_overview_dedupes_and_own_cited_with_www(self):
        p = self.provider()
        self.fake.routes["google"] = (200, AI_INLINE)
        out = p.features("loft conversion london", own_domain="www.acme.example")
        ai = out["ai_overview"]
        self.assertTrue(ai["present"])
        self.assertEqual(ai["cited_domains"], ["acme.example", "other.example", "third.example"])
        self.assertEqual(len(ai["cited_urls"]), 4)
        self.assertTrue(ai["own_cited"])
        self.assertFalse(ai["needed_second_request"])
        self.assertEqual(len(self.fake.urls), 1)
        self.assertTrue(out["present"]["ai_overview"])

    def test_own_domain_without_www_also_matches(self):
        p = self.provider()
        self.fake.routes["google"] = (200, AI_INLINE)
        out = p.features("q", own_domain="acme.example")
        self.assertTrue(out["ai_overview"]["own_cited"])

    def test_own_domain_given_as_url_matches(self):
        p = self.provider()
        self.fake.routes["google"] = (200, AI_INLINE)
        out = p.features("q", own_domain="https://www.acme.example/anything")
        self.assertTrue(out["ai_overview"]["own_cited"])

    def test_own_not_cited_is_false(self):
        p = self.provider()
        self.fake.routes["google"] = (200, AI_INLINE)
        out = p.features("q", own_domain="nobody.example")
        self.assertIs(out["ai_overview"]["own_cited"], False)

    def test_token_only_triggers_exactly_one_second_request(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"ai_overview": {"page_token": "TOK123",
                                                            "serpapi_link": "https://serpapi.com/search.json?engine=google_ai_overview&page_token=TOK123"}})
        self.fake.routes["google_ai_overview"] = (200, {"ai_overview": AI_INLINE["ai_overview"]})
        out = p.features("q", own_domain="acme.example")
        self.assertEqual(len(self.fake.urls), 2)
        self.assertEqual(self.fake.query(0)["engine"], ["google"])
        self.assertEqual(self.fake.query(1)["engine"], ["google_ai_overview"])
        self.assertEqual(self.fake.query(1)["page_token"], ["TOK123"])
        self.assertTrue(self.fake.query(1)["api_key"][0] == "test-key")
        ai = out["ai_overview"]
        self.assertTrue(ai["needed_second_request"])
        self.assertTrue(ai["present"])
        self.assertEqual(ai["cited_domains"], ["acme.example", "other.example", "third.example"])
        self.assertTrue(ai["own_cited"])

    def test_error_only_ai_overview_is_not_present(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"ai_overview": {"error": "Can't generate an AI overview right now. Try again later."}})
        out = p.features("q", own_domain="acme.example")
        self.assertFalse(out["ai_overview"]["present"])
        self.assertFalse(out["ai_overview"]["needed_second_request"])
        self.assertEqual(len(self.fake.urls), 1)

    def test_no_ai_overview_gives_empty_lists(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"organic_results": []})
        out = p.features("q", own_domain="acme.example")
        ai = out["ai_overview"]
        self.assertEqual((ai["present"], ai["cited_urls"], ai["cited_domains"]), (False, [], []))
        self.assertIs(ai["own_cited"], False)
        self.assertFalse(ai["needed_second_request"])
        self.assertFalse(out["present"]["ai_overview"])


class TestOtherFeatures(Base):
    def test_featured_snippet_own_and_not_own(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"answer_box": {"type": "organic_result", "title": "T",
                                                           "link": "https://www.acme.example/loft-cost",
                                                           "snippet": "s"}})
        out = p.features("q", own_domain="acme.example")
        fs = out["featured_snippet"]
        self.assertEqual((fs["present"], fs["url"], fs["domain"], fs["own"]),
                         (True, "https://www.acme.example/loft-cost", "acme.example", True))
        self.assertTrue(out["present"]["featured_snippet"])

        self.fake.routes["google"] = (200, {"answer_box": {"link": "https://elsewhere.example/p"}})
        out = p.features("q", own_domain="acme.example")
        self.assertIs(out["featured_snippet"]["own"], False)

    def test_people_also_ask_skips_non_questions(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"related_questions": [
            {"question": "How much does a loft conversion cost?", "snippet": "x"},
            {"type": "ai_overview"},
            {"question": "Do I need planning permission?"}]})
        out = p.features("q")
        self.assertEqual(out["people_also_ask"], ["How much does a loft conversion cost?",
                                                  "Do I need planning permission?"])
        self.assertTrue(out["present"]["people_also_ask"])

    def test_local_pack_parsing(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"local_results": {"more_locations_link": "x", "places": [
            {"position": 1, "title": "Acme Lofts"}, {"position": 2, "title": "Other Builders"}]}})
        out = p.features("q")
        self.assertEqual(out["local_pack"], {"present": True, "businesses": ["Acme Lofts", "Other Builders"]})
        self.assertTrue(out["present"]["local_pack"])

    def test_no_local_pack(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"organic_results": []})
        out = p.features("q")
        self.assertEqual(out["local_pack"], {"present": False, "businesses": []})
        self.assertFalse(out["present"]["local_pack"])

    def test_other_presence_flags(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"knowledge_graph": {"title": "Loft"}, "top_stories": [{"title": "t"}],
                                            "inline_videos": [{"title": "v"}], "shopping_results": [{"title": "s"}]})
        out = p.features("q")
        self.assertEqual(out["present"], {"ai_overview": False, "featured_snippet": False,
                                          "people_also_ask": False, "local_pack": False,
                                          "knowledge_graph": True, "top_stories": True,
                                          "videos": True, "shopping": True})

    def test_organic_own_position_found(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"organic_results": [
            {"position": 1, "link": "https://a.example/"},
            {"position": 2, "link": "https://b.example/"},
            {"position": 3, "link": "https://www.acme.example/loft"},
            {"position": 4, "link": "https://acme.example/other"}]})
        out = p.features("q", own_domain="acme.example")
        self.assertEqual(out["organic_own_position"], 3)

    def test_organic_own_position_not_found(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {"organic_results": [{"position": 1, "link": "https://a.example/"}]})
        out = p.features("q", own_domain="acme.example")
        self.assertIsNone(out["organic_own_position"])


class TestNoOwnDomain(Base):
    def test_own_related_fields_are_none(self):
        p = self.provider()
        self.fake.routes["google"] = (200, {**AI_INLINE,
                                            "answer_box": {"link": "https://x.example/"},
                                            "organic_results": [{"position": 1, "link": "https://acme.example/"}]})
        out = p.features("loft conversion london")
        self.assertEqual(out["query"], "loft conversion london")
        self.assertEqual(out["engine"], "google")
        self.assertIsNone(out["ai_overview"]["own_cited"])
        self.assertIsNone(out["featured_snippet"]["own"])
        self.assertIsNone(out["organic_own_position"])
        self.assertTrue(out["ai_overview"]["present"])
        self.assertIn("fetched_at", out)
        self.assertEqual(set(out["present"]), set(p.capabilities))


if __name__ == "__main__":
    unittest.main()
