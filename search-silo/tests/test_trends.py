"""Offline tests for trends. The database is a temp-file Store filled with the Store methods; no network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import os
import shutil
import tempfile
import unittest

from search_silo import trends
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

DAY1 = "2026-12-25"
DAY2 = "2026-12-26"
DAY3 = "2026-12-27"


def _at(store: Store, table: str, row_id: int, day: str) -> None:
    store.db.execute(f"UPDATE {table} SET fetched_at=? WHERE id=?", (f"{day}T09:00:00+00:00", row_id))
    store.db.commit()


def _last_id(store: Store, table: str) -> int:
    return store.query(f"SELECT MAX(id) AS id FROM {table}")[0]["id"]


def _serp(store: Store, keyword: str, domains_by_pos: dict[int, str], day: str, engine: str = "google",
          country: str = "gb", status: str = "ok") -> int:
    items = [SerpItem(pos, f"title {pos}", f"https://{dom}/page{pos}") for pos, dom in sorted(domains_by_pos.items())]
    sid = store.save_serp(SerpResponse(engine, "serper", keyword, status=status, items=items), country)
    _at(store, "serp_snapshots", sid, day)
    return sid


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "silo.db"))

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestRankChanges(Base):
    def test_one_snapshot_reports_no_previous_not_a_change(self):
        s = self.store
        _serp(s, "loft conversion", {2: "red.example"}, DAY1)
        out = trends.rank_changes(s, "red.example")
        self.assertEqual(len(out["rows"]), 1)
        row = out["rows"][0]
        self.assertEqual(row["status"], "no_previous_snapshot")
        self.assertEqual(row["current_position"], 2)
        self.assertIsNone(row["previous_position"])
        self.assertIsNone(row["change"])
        self.assertIsNone(row["previous_at"])
        self.assertEqual(out["summary"]["no_previous_snapshot"], 1)
        self.assertEqual(sum(v for k, v in out["summary"].items() if k != "no_previous_snapshot"), 0)

    def test_two_snapshots_classify_each_movement(self):
        s = self.store
        # (keyword, previous positions, current positions)
        cases = {
            "up kw": ({5: "red.example"}, {2: "red.example"}),
            "down kw": ({2: "red.example"}, {6: "red.example"}),
            "same kw": ({3: "red.example"}, {3: "red.example"}),
            "new kw": ({1: "rival.example"}, {4: "red.example"}),
            "lost kw": ({1: "red.example"}, {1: "rival.example"}),
            "none kw": ({1: "rival.example"}, {1: "rival.example"}),
        }
        for kw, (before, _now) in cases.items():
            _serp(s, kw, before, DAY1)
        for kw, (_before, now) in cases.items():
            _serp(s, kw, now, DAY2)
        out = trends.rank_changes(s, "red.example")
        rows = {r["keyword"]: r for r in out["rows"]}
        self.assertEqual([r["keyword"] for r in out["rows"]], sorted(cases))
        self.assertEqual((rows["up kw"]["status"], rows["up kw"]["change"]), ("up", 3))
        self.assertEqual((rows["down kw"]["status"], rows["down kw"]["change"]), ("down", -4))
        self.assertEqual((rows["same kw"]["status"], rows["same kw"]["change"]), ("same", 0))
        self.assertEqual((rows["new kw"]["status"], rows["new kw"]["change"]), ("new", None))
        self.assertIsNone(rows["new kw"]["previous_position"])
        self.assertEqual((rows["lost kw"]["status"], rows["lost kw"]["change"]), ("lost", None))
        self.assertIsNone(rows["lost kw"]["current_position"])
        self.assertEqual((rows["none kw"]["status"], rows["none kw"]["change"]), ("not_ranking", None))
        self.assertEqual(rows["up kw"]["previous_at"], f"{DAY1}T09:00:00+00:00")
        self.assertEqual(rows["up kw"]["current_at"], f"{DAY2}T09:00:00+00:00")
        self.assertEqual(out["summary"], {"up": 1, "down": 1, "same": 1, "new": 1, "lost": 1,
                                          "not_ranking": 1, "no_previous_snapshot": 0})

    def test_non_ok_snapshots_are_ignored_when_choosing_latest_and_previous(self):
        s = self.store
        _serp(s, "ignored kw", {2: "red.example"}, DAY1)
        _serp(s, "ignored kw", {}, DAY2, status="error")
        _serp(s, "ignored kw", {5: "red.example"}, DAY3)
        _serp(s, "failed kw", {}, DAY3, status="error")
        out = trends.rank_changes(s, "red.example")
        self.assertEqual([r["keyword"] for r in out["rows"]], ["ignored kw"])
        row = out["rows"][0]
        self.assertEqual((row["status"], row["change"]), ("down", -3))
        self.assertEqual(row["previous_at"], f"{DAY1}T09:00:00+00:00")

    def test_positions_beyond_top_n_do_not_count(self):
        s = self.store
        _serp(s, "deep then top", {12: "red.example"}, DAY1)
        _serp(s, "deep then top", {4: "red.example"}, DAY2)
        _serp(s, "top then deep", {4: "red.example"}, DAY1)
        _serp(s, "top then deep", {12: "red.example"}, DAY2)
        rows = {r["keyword"]: r for r in trends.rank_changes(s, "red.example", top_n=10)["rows"]}
        self.assertEqual(rows["deep then top"]["status"], "new")
        self.assertIsNone(rows["deep then top"]["previous_position"])
        self.assertEqual(rows["top then deep"]["status"], "lost")
        self.assertIsNone(rows["top then deep"]["current_position"])
        # With a wider window the same data is a real movement.
        wide = {r["keyword"]: r for r in trends.rank_changes(s, "red.example", top_n=15)["rows"]}
        self.assertEqual((wide["deep then top"]["status"], wide["deep then top"]["change"]), ("up", 8))

    def test_www_and_non_www_own_domain_both_match(self):
        s = self.store
        _serp(s, "loft cost", {3: "red.example"}, DAY1)
        _serp(s, "loft cost", {1: "www.red.example"}, DAY2)
        for own in ["www.red.example", "red.example", "https://red.example/"]:
            out = trends.rank_changes(s, own)
            self.assertEqual(out["own_domain"], "red.example")
            self.assertEqual((out["rows"][0]["status"], out["rows"][0]["change"]), ("up", 2))


class TestCompetitorMovement(Base):
    def test_entered_and_dropped_domains_in_top_n(self):
        s = self.store
        # alpha: rival2 drops out, rival3 comes in; rival4 enters at 11 (outside top 10);
        # the own domain falls out of the top 10 but is not reported as a competitor.
        _serp(s, "alpha", {1: "rival1.example", 2: "rival2.example", 3: "red.example"}, DAY1)
        _serp(s, "alpha", {1: "rival1.example", 2: "rival3.example", 11: "rival4.example",
                           12: "red.example"}, DAY2)
        # beta: rival3 enters.
        _serp(s, "beta", {1: "rival1.example", 2: "rival2.example"}, DAY1)
        _serp(s, "beta", {1: "rival1.example", 2: "rival2.example", 3: "rival3.example"}, DAY2)
        # epsilon: rival8 enters.
        _serp(s, "epsilon", {1: "rival1.example"}, DAY1)
        _serp(s, "epsilon", {1: "rival1.example", 2: "rival8.example"}, DAY2)
        # gamma has one snapshot only, so it is not compared.
        _serp(s, "gamma", {1: "rival5.example"}, DAY2)
        out = trends.competitor_movement(s, "red.example")
        self.assertEqual(out["pairs_compared"], 3)
        self.assertEqual(out["entered"], [{"domain": "rival3.example", "keywords": 2},
                                          {"domain": "rival8.example", "keywords": 1}])
        self.assertEqual(out["dropped"], [{"domain": "rival2.example", "keywords": 1}])

    def test_no_previous_snapshots_means_no_pairs(self):
        _serp(self.store, "solo", {1: "rival1.example"}, DAY1)
        out = trends.competitor_movement(self.store, "red.example")
        self.assertEqual((out["pairs_compared"], out["entered"], out["dropped"]), (0, [], []))


class TestAiCitationTrend(Base):
    def _answer(self, query, engine, citations, day, status="ok", own="red.example"):
        aid = self.store.save_ai_answer(query, engine, engine, status, "answer", citations, own)
        _at(self.store, "ai_answers", aid, day)
        return aid

    def test_two_days_including_a_query_with_zero_citations(self):
        self._answer("loft cost", "perplexity", ["https://red.example/loft", "https://rival.example/a"], DAY1)
        self._answer("loft planning", "perplexity", [], DAY1)
        self._answer("loft cost", "perplexity", ["https://rival.example/b"], DAY2)
        self._answer("loft prices", "perplexity", ["https://www.red.example/prices"], DAY2)
        self._answer("loft error", "perplexity", [], DAY2, status="error")
        self._answer("loft cost", "gemini", [], DAY1)
        out = trends.ai_citation_trend(self.store, "red.example")
        self.assertEqual(out["own_domain"], "red.example")
        self.assertEqual(out["engines"]["perplexity"], [
            {"date": DAY1, "queries": 2, "own_cited_in": 1, "share": 0.5},
            {"date": DAY2, "queries": 2, "own_cited_in": 1, "share": 0.5}])
        self.assertEqual(out["engines"]["gemini"], [{"date": DAY1, "queries": 1, "own_cited_in": 0, "share": 0.0}])

    def test_own_is_recomputed_from_domain_not_the_stored_flag(self):
        s = self.store
        self._answer("q own", "chatgpt", ["https://red.example/x"], DAY1)
        self._answer("q other", "chatgpt", ["https://rival.example/x"], DAY1)
        self._answer("q third", "chatgpt", ["https://rival.example/y"], DAY1)
        # Corrupt the stored flags: the first is marked not-own, the second marked own.
        s.db.execute("UPDATE ai_citations SET is_own=0 WHERE domain='red.example'")
        s.db.execute("UPDATE ai_citations SET is_own=1 WHERE domain='rival.example'")
        s.db.commit()
        day = trends.ai_citation_trend(s, "red.example")["engines"]["chatgpt"][0]
        self.assertEqual(day, {"date": DAY1, "queries": 3, "own_cited_in": 1, "share": 0.333})


class TestAiOverviewTrend(Base):
    def _feature(self, query, present, own_cited, day):
        f = {"query": query, "ai_overview": {"present": present}}
        if own_cited is not None:
            f["ai_overview"]["own_cited"] = own_cited
        self.store.save_serp_features(f, "gb")
        _at(self.store, "serp_features", _last_id(self.store, "serp_features"), day)

    def test_per_day_counts(self):
        self._feature("loft cost", True, True, DAY1)
        self._feature("loft planning", False, None, DAY1)
        self._feature("loft cost", True, False, DAY2)
        self._feature("loft prices", True, True, DAY2)
        expected = [
            {"date": DAY1, "keywords_checked": 2, "with_ai_overview": 1, "own_cited": 1},
            {"date": DAY2, "keywords_checked": 2, "with_ai_overview": 2, "own_cited": 1},
        ]
        self.assertEqual(trends.ai_overview_trend(self.store), expected)
        self.assertEqual(trends.ai_overview_trend(self.store, "red.example"), expected)


class TestFullTrends(Base):
    def test_bundles_all_four_with_note(self):
        s = self.store
        _serp(s, "loft cost", {3: "red.example"}, DAY1)
        _serp(s, "loft cost", {2: "red.example"}, DAY2)
        aid = s.save_ai_answer("loft cost", "perplexity", "perplexity", "ok", "a",
                               ["https://red.example/x"], "red.example")
        _at(s, "ai_answers", aid, DAY2)
        out = trends.full_trends(s, "www.red.example", top_n=10)
        self.assertEqual(out["own_domain"], "red.example")
        self.assertEqual(set(out), {"own_domain", "top_n", "rank_changes", "competitor_movement",
                                    "ai_citation_trend", "ai_overview_trend", "note"})
        self.assertEqual(out["rank_changes"]["rows"][0]["change"], 1)
        self.assertIn("vary between runs", out["note"])


if __name__ == "__main__":
    unittest.main()
