"""Comprehensive tests for S4 (cross-site DB isolation), S9 (atomic budgets & global caps),
S10 (export_brief GCS upload no-redirect), L10 (robots.txt whole-line regex), and S13 (--poll-queue)."""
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
from search_silo.store import Store


class TestCrossSiteIsolationS4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "shared.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_alpha_and_bravo_shared_db_full_isolation(self):
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            # Review exact repro: bravo saves SERP + keywords + AI + owned + volumes + features
            bravo.add_keywords(["roofing", "solar panels"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    "google", "serper", "roofing",
                    items=[SerpItem(1, "Bravo Rival", "https://bravo-rival.example/x")],
                    extras={"people_also_ask": ["Bravo PAA?"], "related_searches": ["bravo related"]},
                ),
                "gb",
            )
            bravo.save_serp(
                SerpResponse(
                    "google", "serper", "plumbing",
                    items=[SerpItem(1, "Bravo Plumbing Leak", "https://bravo-plumbing-leak.example/x")],
                    extras={"people_also_ask": ["Bravo Plumbing PAA?"], "related_searches": ["bravo plumbing"]},
                ),
                "gb",
            )
            bravo.save_ai_answer(
                "roofing", "perplexity", "perplexity", "ok", "Bravo roofing answer",
                ["https://bravo-cited.example/y"], "bravo.co.uk",
            )
            bravo.save_ai_answer(
                "plumbing", "perplexity", "perplexity", "ok", "Bravo plumbing answer",
                ["https://bravo-plumbing-cited.example/z"], "bravo.co.uk",
            )
            bravo.save_serp_features(
                {"query": "roofing", "ai_overview": {"present": True, "own_cited": True},
                 "organic_own_position": 2},
                "gb",
            )
            bravo.save_volumes(
                [{"keyword": "roofing", "source": "dataforseo", "avg_monthly_searches": 9999}],
                "gb",
            )
            # Even if bravo saves owned_metrics using alpha's site string, site_domain isolates it
            bravo.save_owned(
                "sc-domain:alpha.co.uk", "gsc",
                [MetricRow(keys={"query": "plumbing", "page": "https://bravo.co.uk/leak"},
                           clicks=777, impressions=8888, ctr=0.08, position=1.0)],
                "2026-12-01", "2026-12-15",
            )

            # Alpha saves its own keyword "plumbing" and tracks "roofing" in keywords table
            alpha.add_keywords(["plumbing", "roofing"], "gb", "research")
            alpha.save_serp(
                SerpResponse(
                    "google", "serper", "plumbing",
                    items=[SerpItem(1, "Alpha Rival", "https://alpha-rival.example/a"),
                           SerpItem(2, "Alpha Own", "https://alpha.co.uk/plumbing")],
                    extras={"people_also_ask": ["Alpha PAA?"], "related_searches": ["alpha related"]},
                ),
                "gb",
            )
            alpha.save_ai_answer(
                "plumbing", "perplexity", "perplexity", "ok", "Alpha answer",
                ["https://alpha-cited.example/b", "https://alpha.co.uk/plumbing"], "alpha.co.uk",
            )
            alpha.save_serp_features(
                {"query": "plumbing", "ai_overview": {"present": False, "own_cited": False},
                 "organic_own_position": 2},
                "gb",
            )
            alpha.save_volumes(
                [{"keyword": "plumbing", "source": "dataforseo", "avg_monthly_searches": 450}],
                "gb",
            )
            alpha.save_owned(
                "sc-domain:alpha.co.uk", "gsc",
                [MetricRow(keys={"query": "plumbing", "page": "https://alpha.co.uk/plumbing"},
                           clicks=12, impressions=200, ctr=0.06, position=4.0)],
                "2026-12-01", "2026-12-15",
            )

            # 1. Keywords strictly scoped; composite PK allows shared keyword "roofing"
            self.assertEqual(alpha.all_keywords("gb"), ["plumbing", "roofing"])
            self.assertEqual(bravo.all_keywords("gb"), ["roofing", "solar panels"])
            self.assertNotIn("solar panels", alpha.all_keywords())

            # 2. latest_snapshot_ids strictly scoped
            alpha_snaps = alpha.latest_snapshot_ids()
            bravo_snaps = bravo.latest_snapshot_ids()
            self.assertEqual(len(alpha_snaps), 1)
            self.assertEqual(len(bravo_snaps), 2)
            self.assertTrue(set(alpha_snaps).isdisjoint(set(bravo_snaps)))

            # 3. _choose_country and _serp_state strictly scoped
            self.assertEqual(export_brief._choose_country(alpha, "roofing", None), (None, []))
            self.assertEqual(export_brief._serp_state(alpha, "roofing", "gb"), ({}, {}))

            # 4. Exact REVIEW repro: alpha's brief for "roofing" returns NO bravo URLs or AI citations
            brief_roofing = export_brief.keyword_brief(alpha, "roofing", "alpha.co.uk")
            self.assertFalse(brief_roofing["data_completeness"]["serp"])
            self.assertEqual(brief_roofing["serp"]["engines"], {})
            self.assertEqual(brief_roofing["ai_citations"], {})
            self.assertNotIn("bravo-rival.example", json.dumps(brief_roofing))
            self.assertNotIn("bravo-cited.example", json.dumps(brief_roofing))

            # 5. Alpha's brief for "plumbing" uses ONLY alpha's SERP, owned_metrics, and AI citations
            brief_plumbing = export_brief.keyword_brief(alpha, "plumbing", "alpha.co.uk")
            self.assertEqual(brief_plumbing["own"]["search_console"]["clicks"], 12)
            self.assertNotIn("bravo-plumbing-leak.example", json.dumps(brief_plumbing))
            self.assertNotIn("bravo-plumbing-cited.example", json.dumps(brief_plumbing))

            # 6. export_briefs exports ONLY alpha's keywords & keeps geo_2027 packet isolated
            alpha_dir = os.path.join(self.tmp, "briefs_alpha")
            res = export_brief.export_briefs(alpha, "alpha.co.uk", alpha_dir)
            self.assertEqual(res["briefs"], 1)
            self.assertEqual(sorted(os.listdir(alpha_dir)), ["index.json", "plumbing.json"])
            stored_briefs = alpha.list_content_briefs("alpha.co.uk")
            self.assertEqual([b["keyword"] for b in stored_briefs], ["plumbing"])
            self.assertNotIn("bravo-plumbing", json.dumps(stored_briefs))

            # 7. citation_report isolated
            rep_a = ai_visibility.citation_report(alpha, "alpha.co.uk")
            self.assertEqual(rep_a["engines"]["perplexity"]["queries"], 1)
            cited_a = {d["domain"] for d in rep_a["engines"]["perplexity"]["most_cited_domains"]}
            self.assertEqual(cited_a, {"alpha-cited.example", "alpha.co.uk"})

            # 8. owned_metrics, keyword_volumes, serp_features isolated
            self.assertEqual(len(alpha.get_owned_metrics("gsc")), 1)
            self.assertEqual(alpha.get_owned_metrics("gsc")[0]["clicks"], 12.0)
            self.assertEqual([v["keyword"] for v in alpha.get_volumes("gb")], ["plumbing"])
            self.assertEqual([f["keyword"] for f in alpha.latest_serp_features("gb")], ["plumbing"])
        finally:
            alpha.close()
            bravo.close()

    def test_legacy_db_migration_and_single_site_backwards_compat(self):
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
        con.execute("INSERT INTO keywords VALUES ('legacy kw', 'gb', 'gsc', '2026-01-01T00:00:00+00:00')")
        cur = con.execute(
            "INSERT INTO serp_snapshots (keyword,country,engine,provider,status,detail,extras_json,fetched_at) "
            "VALUES ('legacy kw','gb','google','serper','ok','', '{}', '2026-01-01T00:00:00+00:00')"
        )
        con.execute(
            "INSERT INTO serp_results VALUES (?,?,?,?,?,?)",
            (cur.lastrowid, 1, "https://legacy-rival.example/x", "legacy-rival.example", "Legacy", ""),
        )
        con.execute(
            "INSERT INTO owned_metrics (site,source,start_date,end_date,query,clicks,impressions,ctr,position,pulled_at) "
            "VALUES ('sc-domain:alpha.co.uk','gsc','2026-01-01','2026-01-31','legacy kw',5,50,0.1,3,'2026-02-01T00:00:00+00:00')"
        )
        con.commit()
        con.close()

        # Scoped tenant must NOT leak unscoped '' legacy rows, and can insert same keyword safely
        scoped = Store(legacy_db, site_domain="alpha.co.uk")
        try:
            self.assertEqual(scoped.all_keywords(), [])
            self.assertEqual(scoped.latest_snapshot_ids(), [])
            self.assertEqual(scoped.get_owned_metrics("gsc"), [])
            brief_scoped = export_brief.keyword_brief(scoped, "legacy kw", "alpha.co.uk")
            self.assertFalse(brief_scoped["data_completeness"]["serp"])
            self.assertIsNone(brief_scoped["own"]["search_console"])
            scoped.add_keywords(["legacy kw"], "gb", "research")
            self.assertEqual(scoped.all_keywords(), ["legacy kw"])
        finally:
            scoped.close()

        # Unscoped Store(site_domain="") keeps single-site backwards compatibility
        unscoped = Store(legacy_db)
        try:
            self.assertEqual(unscoped.all_keywords(), ["legacy kw"])
            self.assertEqual(len(unscoped.latest_snapshot_ids()), 1)
            brief_unscoped = export_brief.keyword_brief(unscoped, "legacy kw", "alpha.co.uk")
            self.assertTrue(brief_unscoped["data_completeness"]["serp"])
            self.assertEqual(brief_unscoped["own"]["search_console"]["clicks"], 5.0)
        finally:
            unscoped.close()


class TestAtomicBudgetS9(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "budget.db")
        self.saved = {
            k: os.environ.pop(k, None)
            for k in ("SEARCH_SILO_GLOBAL_DAILY_CAP", "SEARCH_SILO_GLOBAL_MONTHLY_CAP", "GLOBAL_DAILY_BUDGET_USD")
        }

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_requests_never_exceed_cap(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        init_store = Store(self.db_path, site_domain="alpha.co.uk")
        init_store.set_daily_budget_cap("brave", 5, site_domain="alpha.co.uk")
        init_store.close()

        n_threads = 16
        barrier = threading.Barrier(n_threads)

        def worker(_):
            st = Store(self.db_path, site_domain="alpha.co.uk")
            try:
                barrier.wait(timeout=5)
                ok, _ = st.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk", default_cap=5)
                return ok
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for r in results if r), 5)
        self.assertEqual(sum(1 for r in results if not r), n_threads - 5)

    def test_global_daily_budget_usd_and_double_underscore_global_bucket(self):
        # 1. GLOBAL_DAILY_BUDGET_USD across multiple sites with rollback when exceeded
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        os.environ["GLOBAL_DAILY_BUDGET_USD"] = "0.02"

        st_a = Store(self.db_path, site_domain="alpha.co.uk")
        st_b = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            ok1, info1 = st_a.check_and_consume_budget("serpapi", calls=1)  # 0.01 USD
            ok2, info2 = st_b.check_and_consume_budget("serpapi", calls=1)  # 0.02 USD total
            ok3, info3 = st_b.check_and_consume_budget("serpapi", calls=1)  # exceeds 0.02 USD
            self.assertTrue(ok1)
            self.assertTrue(ok2)
            self.assertEqual(info2["global_spend_usd"], 0.02)
            self.assertFalse(ok3)
            self.assertEqual(info3["global_cap_exceeded"], "usd")
            self.assertEqual(info3["calls_used"], 1)  # bravo's site row rolled back
        finally:
            st_a.close()
            st_b.close()

        # 2. "__global__" bucket across all providers ("_all")
        os.environ.pop("GLOBAL_DAILY_BUDGET_USD", None)
        db2 = os.path.join(self.tmp, "global_bucket.db")
        g_store = Store(db2)
        a_store = Store(db2, site_domain="alpha.co.uk")
        b_store = Store(db2, site_domain="bravo.co.uk")
        try:
            g_store.set_daily_budget_cap("_all", 3, site_domain="__global__")
            self.assertTrue(a_store.check_and_consume_budget("brave", calls=2)[0])
            self.assertTrue(b_store.check_and_consume_budget("serper", calls=1)[0])
            ok_over, info_over = b_store.check_and_consume_budget("serper", calls=1)
            self.assertFalse(ok_over)
            self.assertEqual(info_over["global_cap_exceeded"], "all")
            self.assertEqual(info_over["calls_used"], 1)
        finally:
            g_store.close()
            a_store.close()
            b_store.close()


class TestGcsNoRedirectS10(unittest.TestCase):
    def test_gcs_upload_refuses_redirects(self):
        handler = export_brief._NoRedirectHandler()
        req = urllib.request.Request("https://storage.googleapis.com/upload/test", method="POST")
        for code in (301, 302, 303, 307, 308):
            self.assertIsNone(handler.redirect_request(req, None, code, "Redirect", {}, "https://evil.example/"))

        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
             mock.patch.object(export_brief.auth, "google_access_token", return_value="bearer-secret"), \
             mock.patch.object(
                 export_brief.http._OPENER, "open",
                 side_effect=urllib.error.HTTPError("https://storage.googleapis.com/...", 302, "Found", {}, None),
             ):
            self.assertFalse(export_brief._maybe_upload_gcs("alpha.co.uk", "brief.json", b"{}"))


class TestRobotsRegexL10(unittest.TestCase):
    def test_named_in_robots_exact_line_matching(self):
        robots = (
            "User-agent: Googlebot-News\r\n"
            "Disallow: /\r\n\r\n"
            "User-agent:GPTBot\r\n"
            "Disallow: /\r\n\r\n"
            "  user-agent :  claude-searchbot  # allowed\r\n"
            "Allow: /\r\n\r\n"
            "# User-agent: PerplexityBot\r\n"
        )
        orig_fetch = page_audit.FETCH
        page_audit.FETCH = lambda url: (200, robots, url) if url.endswith("/robots.txt") else (404, "", url)
        try:
            res = ai_visibility.ai_crawler_access("example.com")
        finally:
            page_audit.FETCH = orig_fetch

        bots = {b["bot"]: b for b in res["bots"]}
        self.assertFalse(bots["Googlebot"]["named_in_robots"])
        self.assertTrue(bots["GPTBot"]["named_in_robots"])
        self.assertTrue(bots["Claude-SearchBot"]["named_in_robots"])
        self.assertFalse(bots["PerplexityBot"]["named_in_robots"])


class TestPollQueueS13(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_poll_queue_idle_queued_and_reports_db_errors(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 0)
        body = json.loads(buf.getvalue())
        self.assertEqual(body["status"], "idle")
        self.assertEqual(body["queued_jobs"], 0)
        self.assertEqual(body["external_api_calls"], 0)

        st = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        try:
            st.enqueue_job("example.com", ["research"])
        finally:
            st.close()

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(buf2.getvalue())["status"], "queued")
        self.assertEqual(json.loads(buf2.getvalue())["queued_jobs"], 1)

        # Genuine DB error must be reported as error, NOT swallowed as idle
        with mock.patch.object(Store, "queued_jobs", side_effect=sqlite3.OperationalError("database is locked")):
            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc3 = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc3, 1)
        err_body = json.loads(buf3.getvalue())
        self.assertEqual(err_body["status"], "error")
        self.assertIn("database is locked", err_body["detail"])


if __name__ == "__main__":
    unittest.main()
