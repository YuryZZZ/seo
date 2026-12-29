"""Tests for S4 (cross-site isolation), S9 (atomic budgets & global caps),
S10 (GCS upload no-redirect), S13 (--poll-queue / job_runs), and L10 (robots.txt regex)."""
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

from search_silo import ai_visibility, competitors, export_brief, jobs, page_audit
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store


class TestCrossSiteIsolationS4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "shared.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_alpha_never_sees_bravo_serp_ai_keywords_or_briefs(self):
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            # Review exact repro: bravo saves SERP for "roofing"
            bravo.add_keywords(["roofing", "solar panels"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    "google", "serper", "roofing",
                    items=[SerpItem(1, "Bravo Rival", "https://bravo-rival.example/x")],
                    extras={"people_also_ask": ["Bravo PAA?"], "related_searches": ["bravo related"]},
                ),
                "gb",
            )
            bravo.save_ai_answer(
                "roofing", "perplexity", "perplexity", "ok", "Bravo answer",
                ["https://bravo-cited.example/y"], "bravo.co.uk",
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

            # Alpha saves its own keyword "plumbing" AND also tracks "roofing" in keywords table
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

            # 1. Keywords isolated (and PK allows same keyword "roofing" in both tenants)
            self.assertEqual(alpha.all_keywords("gb"), ["plumbing", "roofing"])
            self.assertEqual(bravo.all_keywords("gb"), ["roofing", "solar panels"])
            self.assertNotIn("solar panels", alpha.all_keywords())

            # 2. Snapshots isolated
            alpha_snaps = alpha.latest_snapshot_ids()
            bravo_snaps = bravo.latest_snapshot_ids()
            self.assertEqual(len(alpha_snaps), 1)
            self.assertEqual(len(bravo_snaps), 1)
            self.assertNotEqual(alpha_snaps, bravo_snaps)

            # 3. Brief for "roofing" on alpha MUST NOT see bravo's SERP or AI citations
            alpha_roofing = export_brief.keyword_brief(alpha, "roofing", "alpha.co.uk")
            self.assertFalse(alpha_roofing["data_completeness"]["serp"])
            self.assertEqual(alpha_roofing["serp"]["engines"], {})
            self.assertEqual(alpha_roofing["ai_citations"], {})
            self.assertNotIn("bravo-rival.example", json.dumps(alpha_roofing))
            self.assertNotIn("bravo-cited.example", json.dumps(alpha_roofing))

            # 4. export_briefs for alpha exports ONLY alpha's keywords
            alpha_dir = os.path.join(self.tmp, "briefs_alpha")
            res = export_brief.export_briefs(alpha, "alpha.co.uk", alpha_dir)
            self.assertEqual(res["briefs"], 1)
            self.assertEqual(sorted(os.listdir(alpha_dir)), ["index.json", "plumbing.json"])

            # 5. citation_report isolated
            rep_a = ai_visibility.citation_report(alpha, "alpha.co.uk")
            self.assertEqual(rep_a["engines"]["perplexity"]["queries"], 1)
            self.assertEqual(rep_a["engines"]["perplexity"]["own_cited_in"], 1)
            cited_a = {d["domain"] for d in rep_a["engines"]["perplexity"]["most_cited_domains"]}
            self.assertEqual(cited_a, {"alpha-cited.example", "alpha.co.uk"})

            # 6. leaderboard, keyword_gaps, full_report isolated
            board_a = competitors.leaderboard(alpha, "alpha.co.uk")
            self.assertEqual({r["domain"] for r in board_a}, {"alpha-rival.example", "alpha.co.uk"})
            gaps_a = competitors.keyword_gaps(alpha, "alpha.co.uk")
            self.assertEqual([g["keyword"] for g in gaps_a], ["plumbing"])
            full_a = competitors.full_report(alpha, "alpha.co.uk")
            self.assertNotIn("bravo-rival.example", json.dumps(full_a))

            # 7. Volumes & SERP features helpers isolated
            self.assertEqual([v["keyword"] for v in alpha.get_volumes("gb")], ["plumbing"])
            self.assertEqual([f["keyword"] for f in alpha.latest_serp_features("gb")], ["plumbing"])
        finally:
            alpha.close()
            bravo.close()

    def test_scoped_tenant_does_not_leak_unscoped_legacy_rows_and_migration_works(self):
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
        sid = cur.lastrowid
        con.execute(
            "INSERT INTO serp_results VALUES (?,?,?,?,?,?)",
            (sid, 1, "https://legacy-rival.example/x", "legacy-rival.example", "Legacy", ""),
        )
        cur_ai = con.execute(
            "INSERT INTO ai_answers (query,engine,provider,status,answer,fetched_at) "
            "VALUES ('legacy kw','perplexity','perplexity','ok','ans','2026-01-01T00:00:00+00:00')"
        )
        con.execute("INSERT INTO ai_citations VALUES (?,1,'https://legacy-cited.example/x','legacy-cited.example',0)", (cur_ai.lastrowid,))
        con.execute(
            "INSERT INTO keyword_volumes VALUES ('legacy kw','gb','test',100,'LOW',1.0,'[]','2026-01-01T00:00:00+00:00')"
        )
        con.execute(
            "INSERT INTO serp_features (keyword,country,ai_overview_present,own_cited_in_ai_overview,data_json,fetched_at) "
            "VALUES ('legacy kw','gb',1,0,'{}','2026-01-01T00:00:00+00:00')"
        )
        con.commit()
        con.close()

        # Scoped tenant must NOT see site_domain='' legacy rows
        scoped = Store(legacy_db, site_domain="alpha.co.uk")
        try:
            self.assertEqual(scoped.all_keywords(), [])
            self.assertEqual(scoped.latest_snapshot_ids(), [])
            self.assertEqual(scoped.get_volumes(), [])
            self.assertEqual(scoped.latest_serp_features(), [])
            self.assertEqual(competitors.leaderboard(scoped, "alpha.co.uk"), [])
            self.assertEqual(ai_visibility.citation_report(scoped, "alpha.co.uk")["engines"], {})
            brief = export_brief.keyword_brief(scoped, "legacy kw", "alpha.co.uk")
            self.assertFalse(brief["data_completeness"]["serp"])
            self.assertEqual(brief["ai_citations"], {})
            # Scoped tenant can add the same keyword without colliding with legacy PK
            scoped.add_keywords(["legacy kw"], "gb", "research")
            self.assertEqual(scoped.all_keywords(), ["legacy kw"])
        finally:
            scoped.close()

        # Unscoped single-site CLI mode MUST still see legacy rows
        unscoped = Store(legacy_db)
        try:
            self.assertEqual(unscoped.all_keywords(), ["legacy kw"])
            self.assertEqual(len(unscoped.latest_snapshot_ids()), 1)
            brief_u = export_brief.keyword_brief(unscoped, "legacy kw", "alpha.co.uk")
            self.assertTrue(brief_u["data_completeness"]["serp"])
        finally:
            unscoped.close()


class TestAtomicBudgetS9(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "budget.db")
        self.saved = {
            k: os.environ.pop(k, None)
            for k in ("SEARCH_SILO_GLOBAL_DAILY_CAP", "SEARCH_SILO_GLOBAL_MONTHLY_CAP")
        }

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_budget_check_is_atomic_for_single_site(self):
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
        check_store = Store(self.db_path, site_domain="alpha.co.uk")
        try:
            rows = check_store.list_budgets_today("alpha.co.uk")
            brave_row = [r for r in rows if r["site_domain"] == "alpha.co.uk" and r["provider"] == "brave"][0]
            self.assertEqual(brave_row["calls_used"], 5)
        finally:
            check_store.close()

    def test_global_daily_and_monthly_caps_across_sites_and_rollback(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "4"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "10"

        st_a = Store(self.db_path, site_domain="alpha.co.uk")
        st_b = Store(self.db_path, site_domain="bravo.co.uk")
        st_c = Store(self.db_path, site_domain="charlie.co.uk")
        try:
            self.assertTrue(st_a.check_and_consume_budget("brave", calls=2)[0])
            self.assertTrue(st_b.check_and_consume_budget("serper", calls=2)[0])
            ok, info = st_c.check_and_consume_budget("gemini_vertex", calls=1)
            self.assertFalse(ok)
            self.assertEqual(info["global_cap_exceeded"], "daily")
            self.assertEqual(info["calls_used"], 0)

            # Confirm charlie's site row was rolled back (no consumed calls persisted)
            c_rows = st_c.query(
                "SELECT calls_used FROM site_api_budgets WHERE site_domain='charlie.co.uk' AND provider='gemini_vertex'"
            )
            self.assertEqual(sum(r["calls_used"] for r in c_rows), 0)
        finally:
            st_a.close()
            st_b.close()
            st_c.close()

        # Monthly cap enforcement with daily cap unlimited
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "5"
        st_d = Store(self.db_path, site_domain="delta.co.uk")
        try:
            self.assertTrue(st_d.check_and_consume_budget("brave", calls=1)[0])
            ok_m, info_m = st_d.check_and_consume_budget("brave", calls=1)
            self.assertFalse(ok_m)
            self.assertEqual(info_m["global_cap_exceeded"], "monthly")
            self.assertEqual(info_m["calls_used"], 1)
        finally:
            st_d.close()

    def test_concurrent_global_cap_across_multiple_sites(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "6"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        init_store = Store(self.db_path)
        init_store.close()

        n_threads = 14
        barrier = threading.Barrier(n_threads)

        def worker(i: int):
            dom = f"site{i}.co.uk"
            st = Store(self.db_path, site_domain=dom)
            try:
                barrier.wait(timeout=5)
                ok, _ = st.check_and_consume_budget("brave", calls=1, default_cap=100)
                return ok
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for r in results if r), 6)


class TestRobotsRegexL10(unittest.TestCase):
    def test_named_in_robots_whole_line_regex(self):
        robots = (
            "User-agent: Googlebot-News\n"
            "Disallow: /\n\n"
            "User-agent:GPTBot\n"
            "Disallow: /\n\n"
            "  user-agent :  claude-searchbot  # search crawler\n"
            "Allow: /\n\n"
            "# User-agent: PerplexityBot\n"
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

    def test_poll_queue_reads_job_runs_table_for_idle_and_queued(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 0)
        res_idle = json.loads(buf.getvalue())
        self.assertEqual(res_idle["status"], "idle")
        self.assertEqual(res_idle["queued_jobs"], 0)
        self.assertEqual(res_idle["external_api_calls"], 0)

        st = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        try:
            jid = st.enqueue_job("example.com", ["research"])
            self.assertGreater(jid, 0)
        finally:
            st.close()

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc2, 0)
        res_queued = json.loads(buf2.getvalue())
        self.assertEqual(res_queued["status"], "queued")
        self.assertEqual(res_queued["queued_jobs"], 1)
        self.assertEqual(res_queued["external_api_calls"], 0)

    def test_poll_queue_does_not_swallow_missing_table_error(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        st = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        st.db.execute("DROP TABLE job_runs")
        st.db.commit()
        st.close()

        buf = io.StringIO()
        with mock.patch("search_silo.store.SCHEMA", ""), \
             mock.patch.object(Store, "_init_sqlite_migrations"), \
             mock.patch.object(jobs, "ensure_job_runs_table"), \
             contextlib.redirect_stdout(buf):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 1)
        res = json.loads(buf.getvalue())
        self.assertEqual(res["status"], "error")
        self.assertIn("job_runs", res["detail"])


class TestGcsUploadNoRedirectS10(unittest.TestCase):
    def test_no_redirect_handler_refuses_redirects(self):
        handler = export_brief._NoRedirectHandler()
        self.assertIsInstance(handler, urllib.request.HTTPRedirectHandler)
        req = urllib.request.Request("https://storage.googleapis.com/upload/test", method="POST")
        self.assertIsNone(handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/steal"))

        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
             mock.patch.object(export_brief.auth, "google_access_token", return_value="tok-secret"), \
             mock.patch.object(
                 export_brief._GCS_OPENER, "open",
                 side_effect=urllib.error.HTTPError("https://storage.googleapis.com/...", 302, "Redirect", {}, None),
             ):
            self.assertFalse(export_brief._maybe_upload_gcs("example.com", "kw.json", b"{}"))


if __name__ == "__main__":
    unittest.main()
