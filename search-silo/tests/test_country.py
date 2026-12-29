"""Offline tests for country handling in competitors, export_brief, report_html and trends, plus
the duplicate-keyword count in fetch_volumes. Temp-file Store only; no network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import os
import shutil
import tempfile
import unittest

from search_silo import competitors, export_brief, report_html, trends
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

OWN = "red.example"


def _serp(store: Store, keyword: str, domains_by_pos: dict[int, str], *, country: str = "gb",
          engine: str = "google", provider: str = "serper", status: str = "ok") -> int:
    items = [SerpItem(position=p, title="t%d" % p, url="https://%s/%s-%d" % (d, keyword.replace(" ", "-"), p))
             for p, d in sorted(domains_by_pos.items())]
    return store.save_serp(SerpResponse(engine=engine, provider=provider, query=keyword, status=status,
                                        items=items), country)


def _audit(store: Store, url: str, domain: str) -> None:
    store.save_audit({"url": url, "domain": domain, "status": "ok", "status_code": 200, "word_count": 800,
                      "h2_count": 3, "schema_types": ["Article"], "has_author": True})


def _read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "country.db"))

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestLeaderboardAndGapsByCountry(Base):
    def setUp(self):
        super().setUp()
        s = self.store
        # GB first, then US, so the US snapshot is the most recent one for the keyword.
        _serp(s, "loft conversion", {1: "rival-gb.example", 2: "red.example"}, country="gb")
        _serp(s, "loft conversion", {1: "rival-us.example", 4: "red.example"}, country="us")
        _audit(s, "https://rival-gb.example/loft-conversion-1", "rival-gb.example")
        _audit(s, "https://rival-us.example/loft-conversion-1", "rival-us.example")

    def test_leaderboard_for_one_country_sees_only_that_country(self):
        gb = {r["domain"] for r in competitors.leaderboard(self.store, OWN, country="gb")}
        us = {r["domain"] for r in competitors.leaderboard(self.store, OWN, country="us")}
        self.assertEqual(gb, {"rival-gb.example", OWN})
        self.assertEqual(us, {"rival-us.example", OWN})

    def test_leaderboard_without_country_keeps_mixing_behaviour(self):
        both = {r["domain"] for r in competitors.leaderboard(self.store, OWN)}
        self.assertEqual(both, {"rival-gb.example", "rival-us.example", OWN})

    def test_keyword_gaps_without_country_returns_one_entry_per_country(self):
        gaps = competitors.keyword_gaps(self.store, OWN)
        self.assertEqual([(g["keyword"], g["country"]) for g in gaps],
                         [("loft conversion", "gb"), ("loft conversion", "us")])
        by_country = {g["country"]: g for g in gaps}
        self.assertEqual(by_country["gb"]["own_positions"], {"google": 2})
        self.assertEqual(by_country["us"]["own_positions"], {"google": 4})
        self.assertEqual(by_country["gb"]["competitor_pages_measured"], 1)
        self.assertEqual(by_country["us"]["benchmark"]["word_count"], 800)

    def test_keyword_gaps_with_country_filters(self):
        gaps = competitors.keyword_gaps(self.store, OWN, country="gb")
        self.assertEqual([(g["keyword"], g["country"]) for g in gaps], [("loft conversion", "gb")])

    def test_full_report_carries_country(self):
        self.assertIsNone(competitors.full_report(self.store, OWN)["country"])
        rep = competitors.full_report(self.store, OWN, country="us")
        self.assertEqual(rep["country"], "us")
        self.assertEqual({r["domain"] for r in rep["leaderboard"]}, {"rival-us.example", OWN})
        self.assertEqual([g["country"] for g in rep["keyword_gaps"]], ["us"])


class TestBriefsByCountry(Base):
    def setUp(self):
        super().setUp()
        s = self.store
        _serp(s, "loft conversion", {1: "rival-gb.example", 2: "red.example"}, country="gb")
        _serp(s, "loft conversion", {1: "rival-us.example", 4: "red.example"}, country="us")

    def test_brief_for_us_uses_us_urls_only(self):
        b = export_brief.keyword_brief(self.store, "loft conversion", OWN, country="us")
        self.assertEqual(b["country"], "us")
        urls = [r["url"] for r in b["serp"]["engines"]["google"]]
        self.assertIn("https://rival-us.example/loft-conversion-1", urls)
        self.assertNotIn("https://rival-gb.example/loft-conversion-1", urls)
        self.assertNotIn("rival-gb.example", json.dumps(b["serp"]))
        self.assertEqual(b["own"]["positions"], {"google": 4})
        self.assertFalse(any("several countries" in m for m in b["missing_data"]))

    def test_brief_without_country_reports_the_mixed_country_note(self):
        b = export_brief.keyword_brief(self.store, "loft conversion", OWN)
        # US was stored last, so it is the country this brief uses.
        self.assertEqual(b["country"], "us")
        self.assertIn("keyword has snapshots for several countries (gb, us); this brief uses us",
                      b["missing_data"])
        self.assertEqual(b["own"]["positions"], {"google": 4})

    def test_brief_for_gb_uses_gb_urls(self):
        b = export_brief.keyword_brief(self.store, "loft conversion", OWN, country="gb")
        self.assertEqual(b["country"], "gb")
        self.assertEqual(b["own"]["positions"], {"google": 2})
        self.assertEqual([c["domain"] for c in b["competitors"]], ["rival-gb.example"])

    def test_export_briefs_skipped_no_serp_count(self):
        s = self.store
        _serp(s, "failed only", {}, country="gb", status="error")
        _serp(s, "failed only", {}, country="gb", engine="bing", status="error")
        out = os.path.join(self.tmp, "briefs")
        res = export_brief.export_briefs(s, OWN, out)
        self.assertEqual(res["briefs"], 2)
        self.assertEqual(res["skipped_no_serp"], 1)
        self.assertEqual(res["complete"], 0)
        failed = _read_json(os.path.join(out, "failed-only.json"))
        self.assertFalse(failed["data_completeness"]["serp"])
        self.assertEqual(failed["country"], "gb")      # the only country with snapshots for this keyword
        index = _read_json(os.path.join(out, "index.json"))
        self.assertEqual({e["keyword"]: e["country"] for e in index},
                         {"loft conversion": "us", "failed only": "gb"})

    def test_export_briefs_country_filter(self):
        out = os.path.join(self.tmp, "us-only")
        res = export_brief.export_briefs(self.store, OWN, out, country="us")
        self.assertEqual(res["briefs"], 1)
        brief = _read_json(os.path.join(out, "loft-conversion.json"))
        self.assertEqual(brief["country"], "us")
        self.assertEqual(res["skipped_no_serp"], 0)


class TestReportByCountry(Base):
    def setUp(self):
        super().setUp()
        s = self.store
        _serp(s, "loft conversion", {2: OWN, 1: "rival-gb.example"}, country="gb")
        _serp(s, "loft cost", {3: OWN, 1: "rival-gb.example"}, country="gb")
        _serp(s, "loft conversion", {9: OWN, 1: "rival-us.example"}, country="us")
        s.save_volumes([{"keyword": "loft conversion", "source": "test", "avg_monthly_searches": 1234}], "gb")
        s.save_volumes([{"keyword": "loft conversion", "source": "test", "avg_monthly_searches": 9876}], "us")

    def test_volume_comes_from_the_requested_country(self):
        gb = report_html.build_report(self.store, OWN, country="gb")
        us = report_html.build_report(self.store, OWN, country="us")
        self.assertIn("1,234", gb)
        self.assertNotIn("9,876", gb)
        self.assertIn("9,876", us)
        self.assertNotIn("1,234", us)
        self.assertNotIn("rival-us.example", gb)
        self.assertIn("Country: gb.", gb)

    def test_average_position_has_one_decimal(self):
        gb = report_html.build_report(self.store, OWN, country="gb")
        # GB positions for the own site are 2 and 3, so the average is 2.5, not "2" or "3".
        self.assertIn('<td class="num">2.5</td>', gb)
        self.assertIn("average position of 2.5", gb)

    def test_no_country_mixes_and_labels_each_country(self):
        out = report_html.build_report(self.store, OWN)
        # positions 2, 3 and 9: average 4.67 shown with one decimal
        self.assertIn('<td class="num">4.7</td>', out)
        self.assertIn("(us)", out)
        self.assertIn("(gb)", out)

    def test_write_report_passes_country_through(self):
        path = os.path.join(self.tmp, "gb.html")
        info = report_html.write_report(self.store, OWN, path, country="gb")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("1,234", text)
        self.assertNotIn("9,876", text)
        self.assertTrue(info["sections"])


class TestTrendsProviderMatch(Base):
    def test_previous_snapshot_from_another_provider_is_not_compared(self):
        s = self.store
        _serp(s, "loft cost", {5: OWN, 1: "rival-gb.example"}, provider="serper")
        _serp(s, "loft cost", {1: OWN, 2: "rival-new.example"}, provider="serpapi")
        out = trends.rank_changes(s, OWN)
        row = out["rows"][0]
        self.assertEqual(row["status"], "no_previous_snapshot")
        self.assertEqual(row["provider"], "serpapi")
        self.assertIsNone(row["previous_position"])
        self.assertIsNone(row["change"])
        self.assertEqual(out["summary"]["no_previous_snapshot"], 1)
        movement = trends.competitor_movement(s, OWN)
        self.assertEqual(movement["pairs_compared"], 0)
        self.assertEqual(movement["entered"], [])

    def test_same_provider_is_still_compared(self):
        s = self.store
        _serp(s, "loft cost", {5: OWN}, provider="serpapi")
        _serp(s, "loft cost", {1: OWN}, provider="serpapi")
        row = trends.rank_changes(s, OWN)["rows"][0]
        self.assertEqual((row["status"], row["change"], row["provider"]), ("up", 4, "serpapi"))

    def test_different_provider_breaks_the_pair_not_the_history(self):
        s = self.store
        _serp(s, "loft cost", {3: OWN}, provider="serper")
        _serp(s, "loft cost", {2: OWN}, provider="serpapi")
        _serp(s, "loft cost", {1: OWN}, provider="serper")  # latest serper vs previous serpapi
        row = trends.rank_changes(s, OWN)["rows"][0]
        self.assertEqual(row["status"], "no_previous_snapshot")


class _FakeVolumeProvider:
    name = "fake_volumes"

    def __init__(self, rows):
        self.rows = rows
        self.seen: list[list[str]] = []

    def volumes(self, keywords, country="gb", language="en"):
        self.seen.append(list(keywords))
        return self.rows


class _FakeRegistry:
    def __init__(self, provider):
        self.provider = provider

    def volume_provider(self):
        return self.provider


class TestFetchVolumesDuplicates(Base):
    def test_duplicates_are_counted_once_after_lowercasing(self):
        prov = _FakeVolumeProvider([{"keyword": "seo", "avg_monthly_searches": 100, "source": "fake"}])
        out = competitors.fetch_volumes(self.store, _FakeRegistry(prov), ["SEO", "seo", " seo "])
        self.assertEqual(prov.seen, [["seo"]])
        self.assertEqual((out["requested"], out["returned"], out["without_volume_data"]), (1, 1, 0))

    def test_partial_coverage_counts_distinct_keywords(self):
        prov = _FakeVolumeProvider([{"keyword": "alpha", "avg_monthly_searches": 5, "source": "fake"}])
        out = competitors.fetch_volumes(self.store, _FakeRegistry(prov), ["Alpha", "alpha", "beta"])
        self.assertEqual((out["requested"], out["returned"], out["without_volume_data"]), (2, 1, 1))

    def test_without_volume_data_is_never_negative(self):
        # The provider answers with keywords that were not asked for, and with repeats.
        prov = _FakeVolumeProvider([{"keyword": "zzz", "avg_monthly_searches": 1, "source": "fake"},
                                    {"keyword": "a", "avg_monthly_searches": 2, "source": "fake"},
                                    {"keyword": "zzz", "avg_monthly_searches": 1, "source": "fake"}])
        out = competitors.fetch_volumes(self.store, _FakeRegistry(prov), ["a", "A "])
        self.assertEqual((out["requested"], out["returned"], out["without_volume_data"]), (1, 1, 0))
        empty = competitors.fetch_volumes(self.store, _FakeRegistry(_FakeVolumeProvider([])), ["x", "X"])
        self.assertEqual((empty["requested"], empty["returned"], empty["without_volume_data"]), (1, 0, 1))


if __name__ == "__main__":
    unittest.main()
