"""Offline tests. All HTTP is faked; nothing here touches the network."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import tempfile
import unittest
import urllib.parse

from search_silo import ai_visibility, competitors, http, page_audit
from search_silo.errors import ProviderError
from search_silo.providers import gsc as gsc_mod
from search_silo.providers.bing import BingWebmaster
from search_silo.registry import Registry
from search_silo.store import Store

KEYS = ["SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
        "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY", "PERPLEXITY_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY",
        "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID"]

PAGE = """<html><head><title>Loft Conversions London | Acme</title>
<meta name="description" content="Loft conversion specialists."><meta property="og:title" content="x">
<link rel="canonical" href="https://acme.example/loft">
<script type="application/ld+json">{"@graph":[{"@type":"LocalBusiness","name":"Acme"},
{"@type":"Article","author":{"@type":"Person","name":"A"},"dateModified":"2026-11-01"}]}</script>
<style>.x{color:red}</style></head><body><h1>Loft conversions</h1><h2>Cost</h2><h2>Process</h2>
<p>one two three four five six</p><img src="a.jpg" alt="loft"><img src="b.jpg">
<a href="/contact">c</a><a href="https://other.example/x">o</a><table></table><ul><li>a</li></ul>
<script>var ignored = "these words do not count";</script></body></html>"""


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
        self._tok = gsc_mod.google_access_token
        gsc_mod.google_access_token = lambda scopes: "test-token"
        self._fetch, self._robots = page_audit.FETCH, page_audit.allowed_by_robots
        page_audit.allowed_by_robots = lambda url: True
        competitors.SLEEP = lambda s: None
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        http.TRANSPORT, http.SLEEP = self._t, self._s
        gsc_mod.google_access_token = self._tok
        page_audit.FETCH, page_audit.allowed_by_robots = self._fetch, self._robots
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)


class TestNoFabrication(Base):
    def test_unconfigured_returns_status_not_data(self):
        reg = Registry()
        st = reg.status()
        self.assertFalse(any(st["engine_coverage"].values()))
        for engine in ["google", "bing", "duckduckgo", "brave"]:
            r = reg.serp("loft conversion london", engine)
            self.assertEqual(r.status, "not_configured")
            self.assertEqual(r.items, [])
        self.assertEqual(self.fake.calls, [])
        self.assertIn("google_custom_search", [u["name"] for u in st["unavailable"]])

    def test_research_without_keys_stores_statuses_only(self):
        store = Store(os.path.join(self.tmp, "a.db"))
        out = competitors.research(store, Registry(), ["loft conversion london"], "red.example", ["google", "bing"])
        self.assertEqual(out["urls_found"], 0)
        self.assertEqual(out["serp_status"], {"google:not_configured": 1, "bing:not_configured": 1})
        self.assertEqual(store.query("SELECT COUNT(*) n FROM serp_results")[0]["n"], 0)


class TestProviders(Base):
    def test_serper_google(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [
            {"position": 1, "title": "A", "link": "https://a.example/p", "snippet": "s"}],
            "peopleAlsoAsk": [{"question": "How much?"}]})
        r = Registry().serp("q", "google")
        self.assertEqual((r.status, r.engine, r.provider), ("ok", "google", "serper"))
        self.assertEqual(r.items[0].url, "https://a.example/p")
        self.assertEqual(r.extras["people_also_ask"], ["How much?"])
        self.assertEqual(self.fake.calls[0]["headers"]["X-API-KEY"], "k")
        self.assertEqual(self.fake.calls[0]["body"]["gl"], "gb")

    def test_serpapi_engine_params(self):
        os.environ["SERPAPI_KEY"] = "k"
        self.fake.routes["serpapi.com"] = (200, {"organic_results": [{"position": 1, "title": "T", "link": "https://b.example/"}]})
        reg = Registry()
        for engine, param in [("bing", "q"), ("duckduckgo", "q"), ("yandex", "text"), ("yahoo", "p")]:
            r = reg.serp("loft", engine)
            self.assertEqual((r.status, r.engine, r.provider), ("ok", engine, "serpapi"))
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.fake.calls[-1]["url"]).query)
            self.assertEqual(qs["engine"], [engine])
            self.assertEqual(qs[param], ["loft"])

    def test_brave(self):
        os.environ["BRAVE_SEARCH_API_KEY"] = "bk"
        self.fake.routes["api.search.brave.com"] = (200, {"web": {"results": [
            {"title": "T1", "url": "https://c.example/", "description": "d"}, {"title": "T2", "url": "https://d.example/"}]}})
        r = Registry().serp("q", "brave")
        self.assertEqual([i.position for i in r.items], [1, 2])
        self.assertEqual(self.fake.calls[0]["headers"]["X-Subscription-Token"], "bk")

    def test_provider_error_becomes_status(self):
        os.environ["BRAVE_SEARCH_API_KEY"] = "bk"
        self.fake.routes["api.search.brave.com"] = (401, {"error": "bad key"})
        r = Registry().serp("q", "brave")
        self.assertEqual(r.status, "error")
        self.assertEqual(r.items, [])

    def test_retry_then_fail(self):
        self.fake.routes["x.example"] = (503, {})
        with self.assertRaises(ProviderError):
            http.request_json("t", "GET", "https://x.example/a", retries=2)
        self.assertEqual(len(self.fake.calls), 3)

    def test_gsc_generative_ai_scope_and_paging(self):
        def handler(call):
            start = call["body"]["startRow"]
            rows = [{"keys": [f"https://red.example/p{start + i}"], "clicks": 1, "impressions": 10,
                     "ctr": 0.1, "position": 3.2} for i in range(2 if start == 0 else 1)]
            return 200, {"rows": rows}
        self.fake.routes["searchAnalytics/query"] = handler
        rows = Registry().gsc.search_analytics("sc-domain:red.example", "2026-04-01", "2026-11-30",
                                               dimensions=["query", "page", "searchAppearance"],
                                               generative_ai=True, row_limit=2)
        self.assertEqual(len(rows), 3)
        first = self.fake.calls[0]
        self.assertEqual(first["body"]["scope"], "generativeAi")
        self.assertEqual(first["body"]["startDate"], "2026-05-18")
        self.assertEqual(first["body"]["dimensions"], ["page"])
        self.assertEqual(first["headers"]["Authorization"], "Bearer test-token")
        self.assertIn("sc-domain%3Ared.example", first["url"])
        self.assertEqual(rows[0].keys, {"page": "https://red.example/p0"})
        self.assertIsNone(rows[0].position)
        with self.assertRaises(ValueError):
            Registry().gsc.search_analytics("s", "a", "b", search_type="news", generative_ai=True)

    def test_gsc_standard_has_no_scope(self):
        self.fake.routes["searchAnalytics/query"] = (200, {"rows": []})
        Registry().gsc.search_analytics("https://red.example/", "2026-11-01", "2026-11-30")
        self.assertNotIn("scope", self.fake.calls[0]["body"])

    def test_bing_dates_and_ctr(self):
        os.environ["BING_WEBMASTER_API_KEY"] = "b"
        self.fake.routes["GetQueryStats"] = (200, {"d": [
            {"Query": "loft", "Date": "/Date(1764547200000-0800)/", "Impressions": 200, "Clicks": 10, "AvgImpressionPosition": 4}]})
        rows = BingWebmaster().query_stats("https://red.example/")
        self.assertEqual(rows[0].keys, {"query": "loft", "date": "2025-12-01"})
        self.assertAlmostEqual(rows[0].ctr, 0.05)


class TestAuditAndReport(Base):
    def test_parse_html(self):
        a = page_audit.parse_html("https://acme.example/loft", PAGE)
        self.assertEqual(a["title"], "Loft Conversions London | Acme")
        self.assertEqual((a["h1_count"], a["h2_count"]), (1, 2))
        self.assertEqual(a["word_count"], 13)   # headings + paragraph + link/list text; script and style excluded
        self.assertEqual((a["images"], a["images_missing_alt"]), (2, 1))
        self.assertEqual((a["internal_links"], a["external_links"]), (1, 1))
        self.assertEqual(a["schema_types"], ["Article", "LocalBusiness", "Person"])
        self.assertTrue(a["has_author"] and a["has_open_graph"])
        self.assertEqual(a["date_modified"], "2026-11-01")

    def test_organisation_author_object_counts(self):
        html = ('<html><head><script type="application/ld+json">{"@type":"Article","author":'
                '{"@type":"Organization","name":"Dept"}}</script></head><body><p>x</p></body></html>')
        self.assertTrue(page_audit.parse_html("https://a.example/", html)["has_author"])

    def test_blocked_by_robots_is_recorded(self):
        page_audit.allowed_by_robots = lambda url: False
        self.assertEqual(page_audit.audit_url("https://a.example/")["status"], "blocked_by_robots")

    def test_research_and_gap_report(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [
            {"position": 1, "title": "Rival 1", "link": "https://rival1.example/loft"},
            {"position": 2, "title": "Rival 2", "link": "https://www.rival2.example/loft"},
            {"position": 7, "title": "Own", "link": "https://red.example/loft"}]})
        thin = "<html><head><title>Own</title></head><body><h1>Own</h1><p>short page</p></body></html>"
        page_audit.FETCH = lambda url: (200, thin if "red.example" in url else PAGE, url)
        store = Store(os.path.join(self.tmp, "b.db"))
        out = competitors.research(store, Registry(), ["Loft Conversion London"], "https://www.red.example", ["google"])
        self.assertEqual(out["audits"], {"ok": 3})
        self.assertEqual(out["authority"], "not_configured")
        rep = competitors.full_report(store, "red.example")
        board = {r["domain"]: r for r in rep["leaderboard"]}
        self.assertEqual(rep["leaderboard"][0]["domain"], "rival1.example")
        self.assertTrue(board["red.example"]["is_own"])
        self.assertIn("rival2.example", board)                      # www stripped
        gap = rep["keyword_gaps"][0]
        self.assertEqual(gap["own_positions"], {"google": 7})
        self.assertEqual(gap["competitor_pages_measured"], 2)
        issues = {g["issue"] for g in gap["gaps"]}
        self.assertTrue({"word_count", "h2_count", "schema_types_missing", "no_author_markup"} <= issues)
        self.assertNotIn("not_ranking", issues)
        # second run uses the 7-day audit cache
        out2 = competitors.research(store, Registry(), ["Loft Conversion London"], "red.example", ["google"])
        self.assertEqual(out2["audits"], {"cached": 3})

    def test_not_ranking_flag(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [{"position": 1, "title": "R", "link": "https://rival1.example/x"}]})
        page_audit.FETCH = lambda url: (200, PAGE, url)
        store = Store(os.path.join(self.tmp, "c.db"))
        competitors.research(store, Registry(), ["kw"], "red.example", ["google"])
        gap = competitors.keyword_gaps(store, "red.example")[0]
        self.assertEqual(gap["gaps"][0]["issue"], "not_ranking")

    def test_owned_metrics_saved(self):
        self.fake.routes["searchAnalytics/query"] = (200, {"rows": [{"keys": ["loft", "https://red.example/"], "clicks": 2, "impressions": 50, "ctr": 0.04, "position": 6}]})
        store = Store(os.path.join(self.tmp, "d.db"))
        rows = Registry().gsc.search_analytics("sc-domain:red.example", "2026-11-01", "2026-11-30")
        self.assertEqual(store.save_owned("sc-domain:red.example", "gsc", rows), 1)
        self.assertEqual(store.query("SELECT query, clicks FROM owned_metrics")[0], {"query": "loft", "clicks": 2.0})
        store.save_owned("s", "gsc", rows, "2026-11-01", "2026-11-30")
        store.save_owned("s", "gsc", rows, "2026-11-01", "2026-11-30")      # same window again
        self.assertEqual(store.query("SELECT COUNT(*) n FROM owned_metrics WHERE site='s'")[0]["n"], 1)


ROBOTS = """User-agent: *
Allow: /

User-agent: GPTBot
Disallow: /

User-agent: OAI-SearchBot
Disallow: /

Sitemap: https://site.example/sitemap.xml
"""


class TestAiVisibility(Base):
    def test_crawler_access(self):
        page_audit.FETCH = lambda url: (200, ROBOTS, url)
        r = ai_visibility.ai_crawler_access("site.example")
        self.assertEqual(r["blocked_search"], ["OAI-SearchBot"])
        self.assertEqual(r["blocked_training"], ["GPTBot"])
        self.assertEqual(r["blocked_user"], [])
        self.assertEqual(r["sitemaps"], ["https://site.example/sitemap.xml"])
        bots = {b["bot"]: b for b in r["bots"]}
        self.assertTrue(bots["PerplexityBot"]["allowed"] and not bots["PerplexityBot"]["named_in_robots"])

    def test_no_robots_means_allowed(self):
        page_audit.FETCH = lambda url: (404, "", url)
        r = ai_visibility.ai_crawler_access("https://site.example/page")
        self.assertEqual((r["status"], r["blocked_search"]), ("no_robots_txt", []))

    def test_readiness_checks_carry_evidence(self):
        thin = ('<html><head><title>T</title><meta name="robots" content="nosnippet">'
                '<link rel="canonical" href="https://other.example/"></head><body><h1>T</h1><p>few words</p></body></html>')
        page_audit.FETCH = lambda url: (200, thin, url)
        r = ai_visibility.ai_readiness("https://site.example/")
        failed = {c["check"] for c in r["checks"] if not c["passed"]}
        self.assertTrue({"content_in_raw_html", "snippets_allowed", "structured_data",
                         "canonical_matches_host", "author_identified"} <= failed)
        self.assertIn("indexable", {c["check"] for c in r["checks"] if c["passed"]})
        page_audit.FETCH = lambda url: (200, PAGE.replace("<p>one", "<p>" + "word " * 400 + "one").replace("<h2>Cost", "<h2>Why</h2><h2>Cost"), url)
        good = ai_visibility.ai_readiness("https://acme.example/loft")
        self.assertEqual(good["passed"], good["total"])

    def test_citations_not_configured_and_configured(self):
        store = Store(os.path.join(self.tmp, "e.db"))
        r = ai_visibility.citation_check(store, Registry(), ["q1"], "site.example")
        self.assertEqual(r["status"], "not_configured")
        self.assertEqual(self.fake.calls, [])
        os.environ["PERPLEXITY_API_KEY"] = "p"

        def handler(call):
            q = call["body"]["messages"][0]["content"]
            cites = ["https://rival.example/a", "https://www.site.example/b"] if q == "q1" else [{"url": "https://rival.example/c"}]
            return 200, {"choices": [{"message": {"content": "answer"}}], "citations": cites}
        self.fake.routes["api.perplexity.ai"] = handler
        r = ai_visibility.citation_check(store, Registry(), ["q1", "q2"], "site.example")
        self.assertEqual(r["engines"]["perplexity"], {"queries_answered": 2, "errors": 0, "own_cited_in": 1, "own_citation_share": 0.5})
        self.assertEqual(self.fake.calls[0]["headers"]["Authorization"], "Bearer p")
        rep = ai_visibility.citation_report(store, "site.example")["engines"]["perplexity"]
        self.assertEqual(rep["queries_without_own_citation"], ["q2"])
        self.assertEqual(rep["most_cited_domains"][0], {"domain": "rival.example", "queries_cited_in": 2, "is_own": False})

    def test_gemini_redirect_links_resolve_to_title_domain(self):
        os.environ["GEMINI_API_KEY"] = "g"
        self.fake.routes["generativelanguage.googleapis.com"] = (200, {"candidates": [{
            "content": {"parts": [{"text": "answer"}]},
            "groundingMetadata": {"groundingChunks": [
                {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc", "title": "www.site.example"}},
                {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/def", "title": "Rival Ltd - Home"}}]}}]})
        store = Store(os.path.join(self.tmp, "f.db"))
        r = ai_visibility.citation_check(store, Registry(), ["q1"], "site.example")
        self.assertEqual(r["engines"]["gemini"]["own_cited_in"], 1)
        doms = [x["domain"] for x in store.query("SELECT domain FROM ai_citations ORDER BY position")]
        self.assertEqual(doms, ["site.example", "vertexaisearch.cloud.google.com"])

    def test_all_three_answer_engines_registered(self):
        self.assertEqual([e.engine for e in Registry().answer_engines()], ["perplexity", "chatgpt", "gemini"])


class TestVolumesAndBacklinks(Base):
    def test_volumes_not_configured_then_saved(self):
        store = Store(os.path.join(self.tmp, "g.db"))
        store.add_keywords(["Alpha", "beta"], "gb", "test")
        self.assertEqual(competitors.fetch_volumes(store, Registry())["status"], "not_configured")
        self.assertEqual(self.fake.calls, [])
        os.environ["DATAFORSEO_LOGIN"], os.environ["DATAFORSEO_PASSWORD"] = "l", "p"
        self.fake.routes["search_volume/live"] = (200, {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [
            {"keyword": "alpha", "search_volume": 1300, "competition": "LOW", "cpc": 1.2,
             "monthly_searches": [{"year": 2026, "month": 11, "search_volume": 1600}]}]}]})
        out = competitors.fetch_volumes(store, Registry())
        self.assertEqual((out["status"], out["requested"], out["returned"], out["without_volume_data"]), ("ok", 2, 1, 1))
        rows = store.query("SELECT keyword, avg_monthly_searches, source FROM keyword_volumes")
        self.assertEqual(rows, [{"keyword": "alpha", "avg_monthly_searches": 1300, "source": "dataforseo_keywords"}])

    def test_backlinks_saved_to_leaderboard(self):
        os.environ["SERPER_API_KEY"] = "k"
        os.environ["DATAFORSEO_LOGIN"], os.environ["DATAFORSEO_PASSWORD"] = "l", "p"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [{"position": 1, "title": "R", "link": "https://rival1.example/x"}]})

        def summary(call):
            target = call["body"][0]["target"]
            return 200, {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [
                {"target": target, "backlinks": 500, "referring_domains": 40 if "rival" in target else 3, "rank": 120}]}]}
        self.fake.routes["backlinks/summary/live"] = summary
        page_audit.FETCH = lambda url: (200, PAGE, url)
        store = Store(os.path.join(self.tmp, "h.db"))
        competitors.research(store, Registry(), ["kw"], "own.example", ["google"])
        out = competitors.fetch_backlinks(store, Registry(), "own.example")
        self.assertEqual((out["domains_requested"], out["saved"], out["failed"]), (2, 2, []))
        board = {r["domain"]: r for r in competitors.leaderboard(store, "own.example")}
        self.assertEqual(board["rival1.example"]["referring_domains"], 40.0)

    def test_serp_features_saved(self):
        store = Store(os.path.join(self.tmp, "i.db"))
        self.assertEqual(competitors.fetch_serp_features(store, Registry(), ["kw"], "own.example")["status"], "not_configured")
        os.environ["SERPAPI_KEY"] = "s"
        self.fake.routes["serpapi.com"] = (200, {
            "ai_overview": {"text_blocks": [{"snippet": "x"}], "references": [{"link": "https://www.own.example/a"}, {"link": "https://rival.example/b"}]},
            "organic_results": [{"position": 4, "link": "https://own.example/a", "title": "t"}]})
        out = competitors.fetch_serp_features(store, Registry(), ["KW"], "own.example")
        self.assertEqual((out["checked"], out["with_ai_overview"], out["own_cited_in_ai_overview"]), (1, 1, 1))
        row = store.query("SELECT keyword, ai_overview_present, own_cited_in_ai_overview, organic_own_position FROM serp_features")[0]
        self.assertEqual(row, {"keyword": "kw", "ai_overview_present": 1, "own_cited_in_ai_overview": 1, "organic_own_position": 4})


if __name__ == "__main__":
    unittest.main()
