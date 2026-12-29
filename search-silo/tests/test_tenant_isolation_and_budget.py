"""Regression tests for S4 (tenant isolation), S9 (atomic budgets & global daily USD cap),
S10 (GCS upload no-redirect), S13 (--poll-queue error logging & real table), and L10 (robots regex)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import contextlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from search_silo import ai_visibility, export_brief, jobs, page_audit
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, Store


class TestTenantIsolationS4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "shared.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exact_review_repro_alpha_never_sees_bravo_roofing(self):
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            bravo.add_keywords(["roofing", "solar"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    "google", "serper", "roofing",
                    items=[SerpItem(1, "Bravo Rival", "https://bravo-rival.example/x")],
                    extras={"people_also_ask": ["Bravo question?"], "related_searches": ["bravo kw"]},
                ),
                "gb",
            )
            bravo.save_ai_answer(
                "roofing", "perplexity", "perplexity", "ok", "Bravo AI answer",
                ["https://bravo-rival.example/x", "https://bravo.co.uk/roof"], "bravo.co.uk",
            )
            bravo.save_owned(
                "sc-domain:alpha.co.uk", "gsc",
                [MetricRow({"query": "roofing", "page": "https://bravo.co.uk/roof"}, clicks=999, impressions=5000, position=1)],
                "2026-11-01", "2026-11-30",
            )
            bravo.save_volumes([{"keyword": "roofing", "source": "dataforseo", "avg_monthly_searches": 8888}], "gb")
            bravo.save_serp_features({"query": "roofing", "ai_overview": {"present": True, "own_cited": True}}, "gb")

            # Alpha also tracks "roofing" in keywords table and has its own "plumbing" SERP
            alpha.add_keywords(["roofing", "plumbing"], "gb", "research")
            alpha.save_serp(
                SerpResponse(
                    "google", "serper", "plumbing",
                    items=[SerpItem(1, "Alpha Rival", "https://alpha-rival.example/p")],
                ),
                "gb",
            )
            alpha.save_ai_answer(
                "plumbing", "perplexity", "perplexity", "ok", "Alpha AI answer",
                ["https://alpha.co.uk/plumbing"], "alpha.co.uk",
            )

            # 1. _choose_country & _serp_state strictly scoped
            self.assertEqual(export_brief._choose_country(alpha, "roofing", None), (None, []))
            self.assertEqual(export_brief._serp_state(alpha, "roofing", "gb"), ({}, {}))

            # 2. keyword_brief for "roofing" on alpha MUST NOT return bravo-rival.example
            brief = export_brief.keyword_brief(alpha, "roofing", "alpha.co.uk")
            self.assertFalse(brief["data_completeness"]["serp"])
            self.assertEqual(brief["serp"]["engines"], {})
            self.assertIsNone(brief["own"]["search_console"])
            self.assertEqual(brief["ai_citations"], {})
            self.assertNotIn("bravo-rival.example", json.dumps(brief))

            # 3. export_briefs exports only alpha's keywords
            out_dir = os.path.join(self.tmp, "alpha_briefs")
            res = export_brief.export_briefs(alpha, "alpha.co.uk", out_dir)
            self.assertEqual(res["briefs"], 1)
            self.assertEqual(sorted(os.listdir(out_dir)), ["index.json", "plumbing.json"])

            # 4. all_keywords, latest_snapshot_ids, citation_report, volumes, serp_features, owned_metrics isolated
            self.assertEqual(alpha.all_keywords("gb"), ["plumbing", "roofing"])
            self.assertEqual(bravo.all_keywords("gb"), ["roofing", "solar"])
            self.assertEqual(len(alpha.latest_snapshot_ids()), 1)
            self.assertNotEqual(alpha.latest_snapshot_ids(), bravo.latest_snapshot_ids())
            self.assertEqual(alpha.get_volumes("gb"), [])
            self.assertEqual(alpha.latest_serp_features("gb"), [])
            self.assertEqual(alpha.get_owned_metrics("gsc"), [])

            cit_alpha = ai_visibility.citation_report(alpha, "alpha.co.uk")
            self.assertEqual(cit_alpha["engines"]["perplexity"]["queries"], 1)
            self.assertNotIn("bravo-rival.example", json.dumps(cit_alpha))
        finally:
            alpha.close()
            bravo.close()

    def test_scoped_store_excludes_legacy_empty_site_domain_rows(self):
        legacy_db = os.path.join(self.tmp, "legacy.db")
        con = sqlite3.connect(legacy_db)
        con.executescript(
            """
            CREATE TABLE keywords (
              keyword TEXT NOT NULL, country TEXT NOT NULL DEFAULT 'gb', source TEXT NOT NULL,
              added_at TEXT NOT NULL, PRIMARY KEY (keyword, country));
            CREATE TABLE serp_snapshots (
              id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT NOT NULL, country TEXT NOT NULL,
              engine TEXT NOT NULL, provider TEXT NOT NULL, status TEXT NOT NULL, detail TEXT,
              extras_json TEXT, fetched_at TEXT NOT NULL);
            CREATE TABLE serp_results (
              snapshot_id INTEGER NOT NULL REFERENCES serp_snapshots(id), position INTEGER NOT NULL,
              url TEXT NOT NULL, domain TEXT NOT NULL, title TEXT, snippet TEXT,
              PRIMARY KEY (snapshot_id, position));
            CREATE TABLE owned_metrics (
              id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, source TEXT NOT NULL,
              start_date TEXT, end_date TEXT, query TEXT, page TEXT, date TEXT,
              clicks REAL, impressions REAL, ctr REAL, position REAL, pulled_at TEXT NOT NULL);
            CREATE TABLE keyword_volumes (
              keyword TEXT NOT NULL, country TEXT NOT NULL, source TEXT NOT NULL, avg_monthly_searches INTEGER,
              competition TEXT, cpc REAL, monthly_json TEXT, fetched_at TEXT NOT NULL,
              PRIMARY KEY (keyword, country, source));
            CREATE TABLE serp_features (
              id INTEGER PRIMARY KEY AUTOINCREMENT, keyword TEXT NOT NULL, country TEXT NOT NULL,
              ai_overview_present INTEGER, own_cited_in_ai_overview INTEGER, featured_snippet_domain TEXT,
              organic_own_position INTEGER, data_json TEXT NOT NULL, fetched_at TEXT NOT NULL);
            CREATE TABLE ai_answers (
              id INTEGER PRIMARY KEY AUTOINCREMENT, query TEXT NOT NULL, engine TEXT NOT NULL,
              provider TEXT NOT NULL, status TEXT NOT NULL, answer TEXT, fetched_at TEXT NOT NULL);
            CREATE TABLE ai_citations (
              answer_id INTEGER NOT NULL REFERENCES ai_answers(id), position INTEGER NOT NULL,
              url TEXT NOT NULL, domain TEXT NOT NULL, is_own INTEGER NOT NULL,
              PRIMARY KEY (answer_id, position));
            """
        )
        con.execute("INSERT INTO keywords VALUES ('roofing', 'gb', 'gsc', '2026-01-01T00:00:00+00:00')")
        cur = con.execute(
            "INSERT INTO serp_snapshots (keyword,country,engine,provider,status,detail,extras_json,fetched_at) "
            "VALUES ('roofing','gb','google','serper','ok','', '{}', '2026-01-01T00:00:00+00:00')"
        )
        con.execute(
            "INSERT INTO serp_results VALUES (?,?,?,?,?,?)",
            (cur.lastrowid, 1, "https://legacy-rival.example/x", "legacy-rival.example", "Legacy", ""),
        )
        con.execute(
            "INSERT INTO owned_metrics (site,source,start_date,end_date,query,clicks,impressions,ctr,position,pulled_at) "
            "VALUES ('sc-domain:alpha.co.uk','gsc','2026-01-01','2026-01-31','roofing',10,100,0.1,3.0,'2026-01-31T00:00:00+00:00')"
        )
        con.commit()
        con.close()

        scoped = Store(legacy_db, site_domain="alpha.co.uk")
        try:
            self.assertEqual(scoped.all_keywords(), [])
            self.assertEqual(scoped.latest_snapshot_ids(), [])
            brief = export_brief.keyword_brief(scoped, "roofing", "alpha.co.uk")
            self.assertFalse(brief["data_completeness"]["serp"])
            self.assertIsNone(brief["own"]["search_console"])
        finally:
            scoped.close()

        legacy = Store(legacy_db)
        try:
            self.assertEqual(legacy.all_keywords(), ["roofing"])
            self.assertEqual(len(legacy.latest_snapshot_ids()), 1)
            brief_leg = export_brief.keyword_brief(legacy, "roofing", "alpha.co.uk")
            self.assertTrue(brief_leg["data_completeness"]["serp"])
            self.assertEqual(brief_leg["own"]["search_console"]["clicks"], 10.0)
        finally:
            legacy.close()


class TestBudgetGuardrailS9(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "budget.db")
        self.saved = {
            k: os.environ.pop(k, None)
            for k in (
                "SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD",
                "GLOBAL_DAILY_BUDGET_USD",
                "SEARCH_SILO_GLOBAL_DAILY_CAP",
                "SEARCH_SILO_GLOBAL_MONTHLY_CAP",
            )
        }

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_threads_cannot_exceed_per_site_cap(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        init_st = Store(self.db_path, site_domain="alpha.co.uk")
        init_st.set_daily_budget_cap("serper", 4, site_domain="alpha.co.uk")
        init_st.close()

        n_threads = 16
        barrier = threading.Barrier(n_threads)
        stores = [Store(self.db_path, site_domain="alpha.co.uk") for _ in range(n_threads)]

        def worker(idx: int):
            st = stores[idx]
            try:
                barrier.wait(timeout=15)
                ok, _ = st.check_and_consume_budget("serper", calls=1, site_domain="alpha.co.uk", default_cap=4)
                return ok
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            outcomes = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for ok in outcomes if ok), 4)
        verify_st = Store(self.db_path, site_domain="alpha.co.uk")
        try:
            rows = verify_st.query(
                "SELECT calls_used FROM site_api_budgets WHERE site_domain='alpha.co.uk' AND provider='serper'"
            )
            self.assertEqual(rows[0]["calls_used"], 4)
        finally:
            verify_st.close()

    def test_global_daily_budget_usd_across_multiple_domains(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD"] = "0.025"
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"

        # Each default call costs $0.01 (or brave = $0.005); with serpapi=$0.01 -> max 2 calls across domains
        init_st = Store(self.db_path)
        init_st.close()
        n_threads = 10
        barrier = threading.Barrier(n_threads)
        stores = [Store(self.db_path, site_domain=f"tenant{idx}.co.uk") for idx in range(n_threads)]

        def worker(idx: int):
            st = stores[idx]
            try:
                barrier.wait(timeout=15)
                ok, info = st.check_and_consume_budget("serpapi", calls=1, default_cap=100)
                return ok, info
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for ok, _ in results if ok), 2)
        st_check = Store(self.db_path)
        try:
            rows = st_check.query(
                "SELECT calls_used, daily_cap FROM site_api_budgets WHERE site_domain=? AND provider=?",
                (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER),
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["calls_used"], 20_000)
            self.assertEqual(rows[0]["daily_cap"], 25_000)
        finally:
            st_check.close()


class TestGcsNoRedirectS10(unittest.TestCase):
    def test_gcs_upload_uses_no_redirect_opener(self):
        handler = export_brief._NoRedirectHandler()
        req = urllib.request.Request("https://storage.googleapis.com/upload/storage/v1/b/bkt/o", method="POST")
        for code in (301, 302, 303, 307, 308):
            self.assertIsNone(handler.redirect_request(req, None, code, "Redirect", {}, "https://evil.example/steal"))
        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
             mock.patch.object(export_brief.auth, "google_access_token", return_value="secret-tok"), \
             mock.patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError("https://storage.googleapis.com", 302, "Found", {}, None)):
            self.assertFalse(export_brief._maybe_upload_gcs("example.com", "brief.json", b"{}"))


class TestPollQueueS13(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_poll_queue_idle_queued_and_logs_db_errors(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        out_idle = io.StringIO()
        with contextlib.redirect_stdout(out_idle):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out_idle.getvalue())["status"], "idle")

        st = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        try:
            st.enqueue_job("example.com", ["research"])
        finally:
            st.close()

        out_q = io.StringIO()
        with contextlib.redirect_stdout(out_q):
            rc_q = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc_q, 0)
        parsed_q = json.loads(out_q.getvalue())
        self.assertEqual(parsed_q["status"], "queued")
        self.assertEqual(parsed_q["queued_jobs"], 1)

        out_err = io.StringIO()
        with mock.patch.object(Store, "queued_jobs", side_effect=sqlite3.OperationalError("simulated db failure")), \
             self.assertLogs("search_silo.jobs", level="ERROR") as logs, \
             contextlib.redirect_stdout(out_err):
            rc_err = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc_err, 1)
        parsed_err = json.loads(out_err.getvalue())
        self.assertEqual(parsed_err["status"], "error")
        self.assertIn("simulated db failure", parsed_err["detail"])
        self.assertTrue(any("simulated db failure" in m for m in logs.output))


class TestRobotsRegexL10(unittest.TestCase):
    def test_robots_regex_distinguishes_googlebot_news_and_nospace(self):
        robots = (
            "User-agent: Googlebot-News\n"
            "Disallow: /\n\n"
            "User-agent:Googlebot\n"
            "Allow: /\n"
        )
        orig = page_audit.FETCH
        page_audit.FETCH = lambda url: (200, robots, url) if url.endswith("/robots.txt") else (404, "", url)
        try:
            res = ai_visibility.ai_crawler_access("example.com")
        finally:
            page_audit.FETCH = orig
        bots = {b["bot"]: b for b in res["bots"]}
        self.assertTrue(bots["Googlebot"]["named_in_robots"])
        self.assertFalse(bots["Bingbot"]["named_in_robots"])

        # Only Googlebot-News present -> Googlebot must be False
        robots_news_only = "User-agent: Googlebot-News\nDisallow: /\n"
        page_audit.FETCH = lambda url: (200, robots_news_only, url) if url.endswith("/robots.txt") else (404, "", url)
        try:
            res2 = ai_visibility.ai_crawler_access("example.com")
        finally:
            page_audit.FETCH = orig
        bots2 = {b["bot"]: b for b in res2["bots"]}
        self.assertFalse(bots2["Googlebot"]["named_in_robots"])


if __name__ == "__main__":
    unittest.main()
