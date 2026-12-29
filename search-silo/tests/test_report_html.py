"""Offline tests for the HTML report. Uses a temp-file SQLite Store; no network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import shutil
import tempfile
import unittest
from collections import Counter
from html.parser import HTMLParser

from search_silo import report_html
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store

OWN = "acme.example"
SECTION_NAMES = ["Where you stand", "Competitor leaderboard", "Keyword gaps", "AI answers",
                 "Google AI Overviews", "Your search performance"]
RIVAL_AUDIT = {"status": "ok", "status_code": 200, "word_count": 1800, "title_length": 55,
               "meta_description_length": 150, "h2_count": 6, "h3_count": 4, "images": 4,
               "images_missing_alt": 0, "internal_links": 12, "external_links": 3, "tables": 1,
               "lists": 3, "videos": 1, "has_author": True, "has_open_graph": True,
               "schema_types": ["Article", "FAQPage"], "date_modified": "2026-11-01"}


class _Balance(HTMLParser):
    TRACK = {"html", "head", "body", "div", "section", "header", "footer", "table", "thead", "tbody",
             "tr", "td", "th", "ul", "li", "p", "h1", "h2", "h3", "main"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.opened: Counter = Counter()
        self.closed: Counter = Counter()
        self.errors: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.TRACK:
            self.opened[tag] += 1
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.TRACK:
            self.closed[tag] += 1
            if self.stack and self.stack[-1] == tag:
                self.stack.pop()
            else:
                self.errors.append("unexpected </%s>, open: %s" % (tag, self.stack[-3:]))


def _audit(url: str, domain: str, base: dict, **over) -> dict:
    return {**base, "url": url, "domain": domain, **over}


def _serp(store: Store, keyword: str, rows: list[tuple[int, str]]) -> None:
    items = [SerpItem(position=p, title="t", url=u) for p, u in rows]
    store.save_serp(SerpResponse(engine="google", provider="serper", query=keyword, status="ok", items=items), "gb")


def populate(store: Store) -> None:
    rivals = {"a": "https://rival-a.example/guide", "b": "https://rival-b.example/guide",
              "c": "https://rival-c.example/guide", "d": "https://rival-d.example/guide"}
    store.add_keywords(["loft conversion london", "loft conversion cost", "best loft"], "gb", "test")
    _serp(store, "loft conversion london", [(1, rivals["a"]), (2, rivals["b"]), (3, rivals["c"]),
                                            (4, "https://acme.example/loft"), (5, rivals["d"])])
    _serp(store, "loft conversion cost", [(1, rivals["a"]), (2, rivals["b"])])
    _serp(store, "best loft", [(1, "https://acme.example/best"), (2, rivals["a"]), (3, rivals["b"])])
    for url in rivals.values():
        store.save_audit(_audit(url, url.split("/")[2], RIVAL_AUDIT))
    store.save_audit(_audit("https://acme.example/loft", OWN, RIVAL_AUDIT,
                            word_count=400, h2_count=2, images=1, has_author=False,
                            schema_types=["Organization"]))
    store.save_audit(_audit("https://acme.example/best", OWN, RIVAL_AUDIT))
    store.save_volumes([{"keyword": "loft conversion london", "source": "google_ads",
                         "avg_monthly_searches": 1900, "competition": "HIGH", "cpc": 2.5, "monthly": []}], "gb")
    store.save_serp_features({"query": "loft conversion london",
                              "ai_overview": {"present": True, "own_cited": False},
                              "featured_snippet": {"domain": "rival-a.example"}, "organic_own_position": 4}, "gb")
    store.save_serp_features({"query": "loft conversion cost",
                              "ai_overview": {"present": False}, "organic_own_position": None}, "gb")
    store.save_ai_answer("best loft conversion company london", "perplexity", "perplexity", "ok", "a",
                         ["https://rival-a.example/guide", "https://acme.example/loft"], OWN,
                         ["rival-a.example", OWN])
    store.save_ai_answer("loft conversion cost london", "perplexity", "perplexity", "ok", "a",
                         ["https://rival-a.example/guide"], OWN, ["rival-a.example"])
    # An older window that must NOT be used: the newest window is the one reported.
    store.save_owned("sc-domain:acme.example", "gsc",
                     [MetricRow({"query": "old query", "page": "https://acme.example/"}, clicks=999, impressions=9999)],
                     "2026-01-01", "2026-03-31")
    store.save_owned("sc-domain:acme.example", "gsc", [
        MetricRow({"query": "loft conversion london", "page": "https://acme.example/loft"}, clicks=120, impressions=3000),
        MetricRow({"query": "loft cost", "page": "https://acme.example/loft"}, clicks=30, impressions=900)],
        "2026-11-01", "2026-12-25")
    store.save_owned("sc-domain:acme.example", "gsc_ai", [
        MetricRow({"query": "loft conversion london", "page": "https://acme.example/loft"}, clicks=7, impressions=200)],
        "2026-11-01", "2026-12-25")


class ReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self._tmp.name, "r.db"))

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_empty_database_renders_hints_without_numbers(self):
        out = report_html.build_report(self.store, OWN)
        self.assertIn("<!DOCTYPE html>", out)
        self.assertIn("python -m search_silo research --own-domain acme.example", out)
        self.assertIn("python -m search_silo ai-citations --own-domain acme.example", out)
        self.assertIn("No AI answer data yet. Run: python -m search_silo ai-citations", out)
        self.assertIn("python -m search_silo serp-features --own-domain acme.example", out)
        self.assertIn("python -m search_silo import-gsc --site sc-domain:acme.example", out)
        self.assertNotIn("<strong>#", out)
        self.assertNotIn("<tr", out)
        self.assertNotIn("does not appear", out)
        info = report_html.write_report(self.store, OWN, os.path.join(self._tmp.name, "empty.html"))
        self.assertEqual(info["sections"], [])

    def test_populated_database_values_and_sections(self):
        populate(self.store)
        out = report_html.build_report(self.store, OWN)
        # header counts: 3 keywords tracked, 4 competitor domains, 6 pages measured
        self.assertIn("3 keywords tracked, 4 competitor domains seen, 6 pages measured", out)
        # where you stand: acme is 3rd by visibility of 5 domains
        self.assertIn("<strong>#3</strong> of 5 domains", out)
        self.assertIn("holds 1 top-3 positions", out)
        # leaderboard: own row highlighted and labelled
        self.assertIn('<tr class="own">', out)
        self.assertIn("acme.example (your site)", out)
        self.assertIn("rival-a.example", out)
        # keyword gaps
        self.assertIn("page is shorter than rivals: 400 vs 1,800 words", out)
        self.assertIn("missing schema types: Article, FAQPage", out)
        self.assertIn("no author markup", out)
        self.assertIn("not ranking in top 10", out)
        self.assertIn("1,900", out)
        self.assertIn("google: 4", out)
        self.assertIn("No gaps against the rivals measured.", out)
        # gap rows: keywords with gaps come before keywords without
        self.assertLess(out.index("<td>loft conversion london</td>"), out.index("<td>best loft</td>"))
        # AI answers
        self.assertIn("50.0%", out)
        self.assertIn("Your site is not cited for these questions", out)
        self.assertIn("loft conversion cost london", out)
        # Google AI Overviews: 1 of 2 keywords shows one, cited in none of them
        self.assertIn("AI Overviews appear for 1 of 2 keywords checked. Your site is cited in 0 of them.", out)
        # search performance: newest window only, totals with separators
        self.assertIn("150 clicks and 3,900 impressions", out)
        self.assertNotIn("999", out)
        self.assertIn("AI features (AI Overviews and AI Mode): 7 clicks", out)
        self.assertIn("Top queries by clicks", out)
        # footer
        self.assertIn("AI answers vary between runs", out)
        self.assertIn("Benchmarks describe pages that rank", out)
        info = report_html.write_report(self.store, OWN, os.path.join(self._tmp.name, "full.html"))
        self.assertEqual(info["sections"], SECTION_NAMES)

    def test_write_report_writes_utf8_file(self):
        populate(self.store)
        path = os.path.join(self._tmp.name, "out", "report.html")
        os.makedirs(os.path.dirname(path))
        info = report_html.write_report(self.store, OWN, path)
        with open(path, "rb") as fh:
            data = fh.read()
        self.assertEqual(info["path"], path)
        self.assertEqual(info["bytes"], len(data))
        self.assertIn("<title>Search report: acme.example</title>", data.decode("utf-8"))

    def test_own_site_absent_from_top_n(self):
        self.store.add_keywords(["loft conversion london"], "gb", "test")
        _serp(self.store, "loft conversion london", [(1, "https://rival-a.example/guide")])
        out = report_html.build_report(self.store, OWN)
        self.assertIn("Your site does not appear in the top 10 for any tracked keyword.", out)
        self.assertNotIn('class="own"', out)

    def test_escapes_database_values(self):
        tag = "<script>alert(1)</script>"
        escaped = "&lt;script&gt;alert(1)&lt;/script&gt;"
        self.store.add_keywords([tag], "gb", "test")
        # A URL cannot carry a host with "/" in it, so the hostile domain is written into the row
        # directly, the way a corrupted or hand-edited database could hold it.
        sid = self.store.save_serp(SerpResponse(engine="google", provider="serper", query=tag, status="ok",
                                                items=[SerpItem(position=1, title="t", url="https://example.test/p")]),
                                   "gb")
        self.store.db.execute("UPDATE serp_results SET domain=? WHERE snapshot_id=?", (tag + ".example", sid))
        self.store.db.commit()
        self.store.save_audit(_audit("https://example.test/p", tag + ".example", RIVAL_AUDIT))
        self.store.save_ai_answer(tag + " question", "perplexity", "perplexity", "ok", "a",
                                  ["https://example.test/p"], OWN, [tag + ".example"])
        self.store.save_owned("sc-domain:" + OWN, "gsc", [MetricRow({"query": tag, "page": "/"}, clicks=1, impressions=2)],
                              "2026-11-01", "2026-12-25")
        out = report_html.build_report(self.store, OWN)
        self.assertNotIn(tag, out)
        self.assertIn(escaped, out)
        self.assertIn(escaped + ".example", out)
        # the own domain is a parameter and is escaped too (domain_of keeps the host before the "/")
        out2 = report_html.build_report(self.store, tag)
        self.assertNotIn(tag, out2)
        self.assertIn("<title>Search report: &lt;script&gt;alert(1)&lt;</title>", out2)

    def test_structure_is_balanced_and_mobile_ready(self):
        populate(self.store)
        out = report_html.build_report(self.store, OWN)
        self.assertTrue(out.startswith("<!DOCTYPE html>"))
        self.assertIn('<html lang="en">', out)
        self.assertIn('name="viewport" content="width=device-width, initial-scale=1"', out)
        self.assertIn("@media (prefers-color-scheme: dark)", out)
        self.assertIn("max-width:1100px", out)
        self.assertIn('<th scope="col"', out)
        self.assertIn('<div class="scroll"><table>', out)
        for banned in ("<script", "<link", "@import", "src=", "href=", "@font-face"):
            self.assertNotIn(banned, out)
        parser = _Balance()
        parser.feed(out)
        parser.close()
        self.assertEqual(parser.errors, [])
        self.assertEqual(parser.stack, [])
        for tag in ("div", "table", "tr", "td", "th", "section"):
            self.assertGreater(parser.opened[tag], 0, tag)
            self.assertEqual(parser.opened[tag], parser.closed[tag], tag)


if __name__ == "__main__":
    unittest.main()
