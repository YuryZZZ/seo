"""Offline tests for research briefs. The database is built with the Store methods; no network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import shutil
import tempfile
import unittest

from search_silo import export_brief
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store

KW = "Loft Conversion London"


def _audit(url, domain, **kw):
    base = {"url": url, "domain": domain, "status": "ok", "status_code": 200, "title_length": 50,
            "meta_description_length": 150, "h3_count": 2, "images": 4, "images_missing_alt": 0,
            "internal_links": 10, "external_links": 3, "tables": 1, "lists": 2, "videos": 0,
            "has_open_graph": True, "date_published": None, "date_modified": None}
    base.update(kw)
    return base


def seed_full(store: Store) -> None:
    store.save_serp(SerpResponse("google", "serper", KW, items=[
        SerpItem(1, "R1", "https://rival1.example/loft"),
        SerpItem(2, "R2", "https://www.rival2.example/loft"),
        SerpItem(7, "Own", "https://red.example/loft")],
        extras={"people_also_ask": ["How much is a loft conversion?", "Do I need planning?"],
                "related_searches": ["loft conversion cost"]}), "gb")
    store.save_serp(SerpResponse("bing", "serpapi", KW, items=[
        SerpItem(1, "R1", "https://rival1.example/loft"),
        SerpItem(3, "Own", "https://red.example/loft")],
        extras={"people_also_ask": ["Do I need planning?", "Is a loft conversion worth it?"],
                "related_searches": ["loft conversion cost", "loft conversion prices"]}), "gb")
    store.save_audit(_audit("https://rival1.example/loft", "rival1.example", word_count=1000, h2_count=6,
                            has_author=True, schema_types=["Article", "FAQPage"],
                            date_modified="2026-11-01"))
    store.save_audit(_audit("https://www.rival2.example/loft", "rival2.example", word_count=800, h2_count=4,
                            has_author=False, schema_types=["Article"], date_published="2026-06-01"))
    store.save_audit(_audit("https://red.example/loft", "red.example", word_count=300, h2_count=2,
                            has_author=False, schema_types=["LocalBusiness"], date_modified="2026-10-01"))
    store.save_owned("sc-domain:red.example", "gsc", [
        MetricRow(keys={"query": "loft conversion london", "page": "https://red.example/loft"},
                  clicks=5, impressions=100, ctr=0.05, position=8),
        MetricRow(keys={"query": "loft conversion london", "page": "https://red.example/guide"},
                  clicks=3, impressions=300, ctr=0.01, position=4)])
    store.save_owned("sc-domain:other.example", "gsc", [
        MetricRow(keys={"query": "loft conversion london"}, clicks=50, impressions=999, position=1)])
    store.save_owned("https://red.example/", "gsc_ai", [
        MetricRow(keys={"query": "loft conversion london"}, clicks=2, impressions=20, position=5),
        MetricRow(keys={"query": "loft conversion london", "page": "https://red.example/loft"},
                  clicks=1, impressions=10, position=5)])
    store.save_ai_answer(KW, "perplexity", "perplexity", "ok", "old", ["https://old.example/x"], "red.example")
    store.save_ai_answer(KW, "perplexity", "perplexity", "ok", "new",
                         ["https://rival1.example/a", "https://www.red.example/loft"], "red.example")
    store.save_ai_answer(KW, "perplexity", "perplexity", "error", "", [], "red.example")
    store.save_ai_answer(KW, "chatgpt", "openai", "ok", "x", ["https://rival2.example/x"], "red.example")


def seed_serp_only(store: Store, keyword: str) -> None:
    store.save_serp(SerpResponse("google", "serper", keyword,
                                 items=[SerpItem(1, "R1", "https://rival1.example/loft")],
                                 extras={"people_also_ask": ["Is it worth it?"], "related_searches": []}), "gb")


def _strip_time(brief: dict) -> dict:
    return {k: v for k, v in brief.items() if k != "generated_at"}


class TestResearchBrief(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fully_populated_keyword(self):
        seed_full(self.store)
        b = export_brief.keyword_brief(self.store, KW, "https://www.red.example")
        self.assertEqual(b["keyword"], "loft conversion london")
        self.assertEqual(b["own_domain"], "red.example")
        self.assertEqual(b["data_completeness"], {"serp": True, "competitor_pages": True,
                                                  "owned_metrics": True, "ai_citations": True})
        self.assertEqual(b["missing_data"], [])
        self.assertEqual(sorted(b["serp"]["engines"]), ["bing", "google"])
        self.assertEqual(b["serp"]["engines"]["google"][0],
                         {"position": 1, "url": "https://rival1.example/loft", "domain": "rival1.example", "title": "R1"})
        # PAA merged across engines (bing first, name order), duplicates removed
        self.assertEqual(b["serp"]["people_also_ask"], ["Do I need planning?", "Is a loft conversion worth it?",
                                                        "How much is a loft conversion?"])
        self.assertEqual(b["serp"]["related_searches"], ["loft conversion cost", "loft conversion prices"])
        # own site positions and ranking URL
        self.assertEqual(b["own"]["positions"], {"google": 7, "bing": 3})
        self.assertEqual(b["own"]["ranking_url"], "https://red.example/loft")
        # Search Console: only this own site; sums and impression-weighted position
        self.assertEqual(b["own"]["search_console"], {"clicks": 8, "impressions": 400, "avg_position": 5.0})
        self.assertEqual(b["own"]["ai_feature_clicks"], 3)
        # competitors and their measured pages
        comp = {c["domain"]: c for c in b["competitors"]}
        self.assertEqual([c["domain"] for c in b["competitors"]], ["rival1.example", "rival2.example"])
        self.assertEqual(comp["rival1.example"]["best_position"], 1)
        self.assertEqual(comp["rival1.example"]["word_count"], 1000)
        self.assertEqual(comp["rival1.example"]["schema_types"], ["Article", "FAQPage"])
        self.assertTrue(comp["rival1.example"]["has_author"])
        self.assertEqual(comp["rival2.example"]["url"], "https://www.rival2.example/loft")
        self.assertIsNone(comp["rival2.example"]["date_modified"])
        # benchmark and gaps come from competitors.keyword_gaps
        self.assertEqual(b["benchmark"]["word_count"], 900)
        issues = {g["issue"]: g for g in b["gaps"]}
        self.assertEqual((issues["word_count"]["own"], issues["word_count"]["competitor_median"]), (300, 900))
        self.assertIn("no_author_markup", issues)
        # AI citations: latest ok answer per engine only; error and older answers ignored
        self.assertEqual(b["ai_citations"], {
            "chatgpt": {"own_cited": False, "cited_domains": ["rival2.example"]},
            "perplexity": {"own_cited": True, "cited_domains": ["rival1.example", "red.example"]}})

    def test_serp_only_keyword_names_missing_inputs_without_numbers(self):
        kw = "Loft Conversion Cost UK"
        seed_serp_only(self.store, kw)
        b = export_brief.keyword_brief(self.store, kw, "red.example")
        self.assertEqual(b["data_completeness"], {"serp": True, "competitor_pages": False,
                                                  "owned_metrics": False, "ai_citations": False})
        self.assertEqual(b["missing_data"], [
            "no related searches stored for this keyword",
            "competitor page not measured: https://rival1.example/loft",
            "benchmark unavailable: no competitor pages measured",
            "no Search Console rows for this keyword",
            "no AI-feature Search Console rows for this keyword",
            "no successful AI answer recorded for this keyword"])
        self.assertEqual(b["own"], {"positions": {}, "ranking_url": None,
                                    "search_console": None, "ai_feature_clicks": None})
        self.assertEqual(b["ai_citations"], {})
        self.assertEqual(b["benchmark"], {})
        self.assertEqual(b["gaps"], [])
        self.assertIsNone(b["competitors"][0]["word_count"])
        self.assertIsNone(b["competitors"][0]["schema_types"])

    def test_keyword_never_searched(self):
        b = export_brief.keyword_brief(self.store, "never searched", "red.example")
        self.assertEqual(b["serp"], {"engines": {}, "people_also_ask": [], "related_searches": []})
        self.assertEqual(b["missing_data"][0], "no successful SERP snapshot for this keyword")
        self.assertFalse(any(b["data_completeness"].values()))

    def test_keyword_case_insensitive(self):
        seed_full(self.store)
        upper = export_brief.keyword_brief(self.store, "LOFT CONVERSION LONDON", "red.example")
        lower = export_brief.keyword_brief(self.store, "loft conversion london", "red.example")
        self.assertEqual(_strip_time(upper), _strip_time(lower))
        self.assertEqual(upper["own"]["search_console"]["clicks"], 8)

    def test_slug_rules(self):
        self.assertEqual(export_brief.slug("Loft Conversion: London & Kent!"), "loft-conversion-london-kent")
        self.assertEqual(export_brief.slug("  ??  "), "keyword")
        self.assertEqual(len(export_brief.slug("a" * 200)), 80)
        self.assertLessEqual(len(export_brief.slug("a " * 100)), 80)
        self.assertFalse(export_brief.slug("a " * 100).endswith("-"))

    def test_export_briefs_writes_files_and_index(self):
        seed_full(self.store)
        seed_serp_only(self.store, "Loft Conversion Cost UK")
        seed_serp_only(self.store, "loft conversion london!")   # same slug as KW: must not overwrite it
        seed_serp_only(self.store, "INDEX")                      # slug collides with index.json
        out = os.path.join(self.tmp, "briefs")
        res = export_brief.export_briefs(self.store, "https://www.red.example", out)
        self.assertEqual(res, {"out_dir": out, "briefs": 4, "complete": 1, "skipped_no_serp": 0})
        self.assertEqual(sorted(os.listdir(out)), ["index-2.json", "index.json", "loft-conversion-cost-uk.json",
                                                   "loft-conversion-london-2.json", "loft-conversion-london.json"])
        with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
            index = json.load(fh)
        self.assertEqual([(e["keyword"], e["file"]) for e in index], [
            ("index", "index-2.json"),
            ("loft conversion cost uk", "loft-conversion-cost-uk.json"),
            ("loft conversion london", "loft-conversion-london.json"),
            ("loft conversion london!", "loft-conversion-london-2.json")])
        self.assertTrue(all(index[2]["data_completeness"].values()))
        with open(os.path.join(out, "loft-conversion-london.json"), encoding="utf-8") as fh:
            written = json.load(fh)
        self.assertEqual(_strip_time(written),
                         _strip_time(export_brief.keyword_brief(self.store, KW, "red.example")))


if __name__ == "__main__":
    unittest.main()
