"""Regression tests for S4 (cross-site isolation), S9 (atomic & global budgets),
S10 (export_brief GCS no-redirect), S13 (jobs --poll-queue), and L10 (robots.txt regex)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import contextlib
import http.server as http_server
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

from search_silo import ai_visibility, competitors, export_brief, http, jobs, page_audit
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, SCHEMA_POSTGRES, _SITE_INDEXES, Store


class TestCrossSiteIsolationS4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "shared.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_s4_alpha_bravo_shared_db_isolation(self):
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            # Exact S4 repro: bravo saves SERP, keywords, AI answer, owned metrics for "roofing"
            bravo.add_keywords(["roofing", "solar panels"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    "google", "serper", "roofing",
                    items=[SerpItem(1, "Bravo", "https://bravo-rival.example/x")],
                    extras={"people_also_ask": ["Bravo PAA?"], "related_searches": ["bravo related"]},
                ),
                "gb",
            )
            bravo.save_ai_answer(
                "roofing", "perplexity", "perplexity", "ok", "Bravo answer",
                ["https://bravo-cited.example/y"], "bravo.co.uk",
            )
            bravo.save_owned(
                "sc-domain:bravo.co.uk", "gsc",
                [MetricRow({"query": "roofing", "page": "/r"}, 99, 1000, 0.099, 1.5)],
                "2026-11-01", "2026-11-30",
            )

            # Alpha tracks "plumbing" and also "roofing" in keywords table (same PK keyword+country, diff site_domain)
            alpha.add_keywords(["plumbing", "roofing"], "gb", "research")
            alpha.save_serp(
                SerpResponse(
                    "google", "serper", "plumbing",
                    items=[
                        SerpItem(1, "Alpha Rival", "https://alpha-rival.example/a"),
                        SerpItem(2, "Alpha Own", "https://alpha.co.uk/plumbing"),
                    ],
                    extras={"people_also_ask": ["Alpha PAA?"], "related_searches": ["alpha related"]},
                ),
                "gb",
            )
            alpha.save_ai_answer(
                "plumbing", "perplexity", "perplexity", "ok", "Alpha answer",
                ["https://alpha-cited.example/b", "https://alpha.co.uk/plumbing"], "alpha.co.uk",
            )
            alpha.save_owned(
                "sc-domain:alpha.co.uk", "gsc",
                [MetricRow({"query": "plumbing", "page": "/p"}, 12, 200, 0.06, 3.0)],
                "2026-11-01", "2026-11-30",
            )

            # 1. Store.all_keywords & Store.latest_snapshot_ids strictly isolated
            self.assertEqual(alpha.all_keywords("gb"), ["plumbing", "roofing"])
            self.assertEqual(bravo.all_keywords("gb"), ["roofing", "solar panels"])
            self.assertEqual(len(alpha.latest_snapshot_ids()), 1)
            self.assertEqual(len(bravo.latest_snapshot_ids()), 1)
            self.assertNotEqual(alpha.latest_snapshot_ids(), bravo.latest_snapshot_ids())

            # 2. export_brief._choose_country and _serp_state strictly isolated
            self.assertEqual(export_brief._choose_country(alpha, "roofing", None), (None, []))
            self.assertEqual(export_brief._choose_country(bravo, "roofing", None), ("gb", ["gb"]))
            self.assertEqual(export_brief._serp_state(alpha, "roofing", "gb"), ({}, {}))
            ok_b, _ = export_brief._serp_state(bravo, "roofing", "gb")
            self.assertIn("google", ok_b)

            # 3. export_brief.keyword_brief for alpha + "roofing" must NOT leak bravo's URLs or AI citations
            brief_alpha_roofing = export_brief.keyword_brief(alpha, "roofing", "alpha.co.uk")
            self.assertEqual(brief_alpha_roofing["serp"]["engines"], {})
            self.assertEqual(brief_alpha_roofing["ai_citations"], {})
            self.assertIsNone(brief_alpha_roofing["own"]["search_console"])
            self.assertNotIn("bravo-rival.example", json.dumps(brief_alpha_roofing))
            self.assertNotIn("bravo-cited.example", json.dumps(brief_alpha_roofing))

            # 4. export_brief.export_briefs exports ONLY alpha's researched keywords
            out_dir = os.path.join(self.tmp, "alpha_briefs")
            res = export_brief.export_briefs(alpha, "alpha.co.uk", out_dir)
            self.assertEqual(res["briefs"], 1)
            self.assertEqual(sorted(os.listdir(out_dir)), ["index.json", "plumbing.json"])

            # 5. ai_visibility.citation_report strictly isolated
            rep_a = ai_visibility.citation_report(alpha, "alpha.co.uk")
            self.assertEqual(rep_a["engines"]["perplexity"]["queries"], 1)
            cited_a = {d["domain"] for d in rep_a["engines"]["perplexity"]["most_cited_domains"]}
            self.assertEqual(cited_a, {"alpha-cited.example", "alpha.co.uk"})
            self.assertNotIn("bravo-cited.example", cited_a)

            # 6. competitors leaderboard / keyword_gaps isolated
            self.assertEqual(
                {r["domain"] for r in competitors.leaderboard(alpha, "alpha.co.uk")},
                {"alpha-rival.example", "alpha.co.uk"},
            )
            self.assertEqual([g["keyword"] for g in competitors.keyword_gaps(alpha, "alpha.co.uk")], ["plumbing"])
        finally:
            alpha.close()
            bravo.close()

    def test_s4_legacy_sqlite_migration_and_unscoped_compatibility(self):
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
        con.execute(
            "INSERT INTO serp_results VALUES (?,?,?,?,?,?)",
            (cur.lastrowid, 1, "https://legacy-rival.example/x", "legacy-rival.example", "Legacy", ""),
        )
        cur_ai = con.execute(
            "INSERT INTO ai_answers (query,engine,provider,status,answer,fetched_at) "
            "VALUES ('legacy kw','perplexity','perplexity','ok','ans','2026-01-01T00:00:00+00:00')"
        )
        con.execute(
            "INSERT INTO ai_citations VALUES (?,1,'https://legacy-cited.example/x','legacy-cited.example',0)",
            (cur_ai.lastrowid,),
        )
        con.commit()
        con.close()

        # Scoped tenant must NOT leak legacy '' rows; migration must be idempotent and allow same keyword
        scoped = Store(legacy_db, site_domain="alpha.co.uk")
        try:
            self.assertEqual(scoped.all_keywords(), [])
            self.assertEqual(scoped.latest_snapshot_ids(), [])
            self.assertEqual(ai_visibility.citation_report(scoped, "alpha.co.uk")["engines"], {})
            brief_s = export_brief.keyword_brief(scoped, "legacy kw", "alpha.co.uk")
            self.assertFalse(brief_s["data_completeness"]["serp"])
            scoped.add_keywords(["legacy kw"], "gb", "research")
            self.assertEqual(scoped.all_keywords(), ["legacy kw"])
        finally:
            scoped.close()

        # Re-opening scoped Store runs idempotent migrations cleanly
        scoped2 = Store(legacy_db, site_domain="alpha.co.uk")
        try:
            self.assertEqual(scoped2.all_keywords(), ["legacy kw"])
        finally:
            scoped2.close()

        # Unscoped legacy Store(path) still reads all legacy rows
        unscoped = Store(legacy_db)
        try:
            self.assertEqual(unscoped.all_keywords(), ["legacy kw"])
            self.assertEqual(len(unscoped.latest_snapshot_ids()), 1)
            self.assertTrue(export_brief.keyword_brief(unscoped, "legacy kw", "alpha.co.uk")["data_completeness"]["serp"])
        finally:
            unscoped.close()

    def test_s4_postgres_schema_sql_and_idempotent_migration(self):
        sql_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "docs",
            "schema_postgres.sql",
        )
        with open(sql_path, encoding="utf-8") as fh:
            pg_sql = fh.read()

        for expected in (
            "PRIMARY KEY (keyword, country, site_domain)",
            "PRIMARY KEY (keyword, country, source, site_domain)",
            "CREATE TABLE IF NOT EXISTS job_runs",
            "CREATE TABLE IF NOT EXISTS site_api_budgets",
        ):
            self.assertIn(expected, pg_sql)
            self.assertIn(expected, SCHEMA_POSTGRES)
        site_idx_sql = "\n".join(_SITE_INDEXES)
        for idx_name in ("ix_keywords_site", "ix_serp_snapshots_site"):
            self.assertIn(idx_name, pg_sql)
            self.assertIn(idx_name, site_idx_sql)

        executed: list[str] = []

        class FakeCursor:
            def __init__(self):
                self._rows: list[dict] = []

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=()):
                executed.append(sql)
                if "pg_index" in sql:
                    self._rows = [{"attname": "keyword"}, {"attname": "country"}]
                elif "pg_constraint" in sql:
                    self._rows = [{"conname": "keywords_pkey"}]
                else:
                    self._rows = []

            def fetchall(self):
                return list(self._rows)

            def fetchone(self):
                return self._rows[0] if self._rows else None

        class FakePgConn:
            def cursor(self):
                return FakeCursor()

            def commit(self):
                pass

        with mock.patch("search_silo.store._connect_postgres", return_value=(FakePgConn(), "psycopg")):
            st = Store("postgresql://user:pass@localhost/search_silo", site_domain="alpha.co.uk")
            self.assertTrue(st.is_postgres)
        joined = "\n".join(executed)
        self.assertIn("ALTER TABLE keywords ADD COLUMN IF NOT EXISTS site_domain", joined)
        self.assertIn("ALTER TABLE keywords DROP CONSTRAINT IF EXISTS keywords_pkey", joined)
        self.assertIn("ALTER TABLE keywords ADD PRIMARY KEY (keyword, country, site_domain)", joined)


class TestAtomicBudgetS9(unittest.TestCase):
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

    def test_s9_concurrent_single_site_cap_is_atomic(self):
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

    def test_s9_global_daily_budget_usd_prevents_arbitrary_domain_bypass(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD"] = "0.02"
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"

        for i in range(1, 5):
            st = Store(self.db_path, site_domain=f"arbitrary-{i}.co.uk")
            try:
                ok, info = st.check_and_consume_budget("brave", calls=1, default_cap=500)
                self.assertTrue(ok)
                self.assertAlmostEqual(info["global_daily_budget_usd"], 0.02)
            finally:
                st.close()

        # 5th brand-new own_domain MUST be blocked by __global__ spend ledger and rolled back
        st5 = Store(self.db_path, site_domain="arbitrary-5.co.uk")
        try:
            ok5, info5 = st5.check_and_consume_budget("brave", calls=1, default_cap=500)
            self.assertFalse(ok5)
            self.assertEqual(info5["global_cap_exceeded"], "usd")
            self.assertEqual(info5["calls_used"], 0)
            rows5 = st5.query(
                "SELECT calls_used FROM site_api_budgets WHERE site_domain='arbitrary-5.co.uk' AND provider='brave'"
            )
            self.assertTrue(not rows5 or rows5[0]["calls_used"] == 0)
            ledger = st5.list_budgets_today("arbitrary-1.co.uk")
            self.assertTrue(
                any(r["site_domain"] == GLOBAL_BUDGET_SITE and r["provider"] == GLOBAL_USD_PROVIDER for r in ledger)
            )
        finally:
            st5.close()

    def test_s9_global_daily_budget_usd_env_var_alias_and_zero_blocks(self):
        os.environ["GLOBAL_DAILY_BUDGET_USD"] = "0.01"
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        st1 = Store(self.db_path, site_domain="one.example")
        st2 = Store(self.db_path, site_domain="two.example")
        try:
            ok1, _ = st1.check_and_consume_budget("perplexity", calls=1)
            self.assertTrue(ok1)
            ok2, info2 = st2.check_and_consume_budget("perplexity", calls=1)
            self.assertFalse(ok2)
            self.assertEqual(info2["global_cap_exceeded"], "usd")
        finally:
            st1.close()
            st2.close()

        os.environ["GLOBAL_DAILY_BUDGET_USD"] = "0"
        st3 = Store(self.db_path, site_domain="three.example")
        try:
            ok3, info3 = st3.check_and_consume_budget("brave", calls=1)
            self.assertFalse(ok3)
            self.assertEqual(info3["global_cap_exceeded"], "usd")
        finally:
            st3.close()

    def test_s9_concurrent_global_budget_usd_across_arbitrary_domains(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD"] = "0.025"
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        Store(self.db_path).close()

        n_threads = 12
        barrier = threading.Barrier(n_threads)

        def worker(i: int):
            st = Store(self.db_path, site_domain=f"tenant-{i}.co.uk")
            try:
                barrier.wait(timeout=5)
                ok, _ = st.check_and_consume_budget("brave", calls=1, default_cap=500)
                return ok
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for r in results if r), 5)
        self.assertEqual(sum(1 for r in results if not r), 7)

    def test_s9_global_ledger_row_enforced_without_env_var(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_CAP"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        admin = Store(self.db_path)
        admin.set_daily_budget_cap("brave", 2, site_domain=GLOBAL_BUDGET_SITE)
        admin.close()

        for i in range(1, 3):
            st = Store(self.db_path, site_domain=f"fresh-{i}.co.uk")
            try:
                self.assertTrue(st.check_and_consume_budget("brave", calls=1)[0])
            finally:
                st.close()

        st3 = Store(self.db_path, site_domain="fresh-3.co.uk")
        try:
            ok3, info3 = st3.check_and_consume_budget("brave", calls=1)
            self.assertFalse(ok3)
            self.assertEqual(info3["global_cap_exceeded"], "provider")
        finally:
            st3.close()


class TestGcsUploadNoRedirectS10(unittest.TestCase):
    def test_s10_no_redirect_opener_blocks_redirects_carrying_bearer_token(self):
        handler = export_brief._NoRedirectHandler()
        req = urllib.request.Request("https://storage.googleapis.com/upload/test", method="POST")
        for code in (301, 302, 303, 307, 308):
            self.assertIsNone(handler.redirect_request(req, None, code, "Redirect", {}, "https://evil.example/steal"))

        # Real local HTTP server test proving no_redirect_urlopen never follows 302 or forwards Bearer token
        received: list[tuple[str, str | None]] = []

        class _RedirectHandler(http_server.BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, self.headers.get("Authorization")))
                if self.path == "/upload":
                    self.send_response(302)
                    self.send_header("Location", "/steal")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        srv = http_server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            local_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/upload",
                data=b"{}",
                headers={"Authorization": "Bearer gcs-secret-token"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                http.no_redirect_urlopen(local_req, timeout=5)
            self.assertEqual(ctx.exception.code, 302)
            self.assertEqual(received, [("/upload", "Bearer gcs-secret-token")])
        finally:
            srv.shutdown()
            srv.server_close()

        # Verify export_brief._maybe_upload_gcs returns False when redirect is refused
        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
             mock.patch.object(export_brief.auth, "google_access_token", return_value="tok-secret"), \
             mock.patch.object(
                 export_brief.http, "no_redirect_urlopen",
                 side_effect=urllib.error.HTTPError("https://storage.googleapis.com/...", 302, "Found", {}, None),
             ):
            self.assertFalse(export_brief._maybe_upload_gcs("example.com", "kw.json", b"{}"))


class TestPollQueueS13(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_s13_poll_queue_empty_and_queued_shared_db(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_dsn_like = os.path.join(self.tmp, "shared_{domain}.db")
        shared_db = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(
                {"db": shared_db, "sites": [{"domain": "alpha.co.uk"}, {"domain": "bravo.co.uk"}]},
                fh,
            )

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 0)
        idle = json.loads(buf.getvalue())
        self.assertEqual(idle["status"], "idle")
        self.assertEqual(idle["queued_jobs"], 0)
        self.assertEqual(idle["external_api_calls"], 0)

        st_a = Store(jobs.db_path_for(shared_db, "alpha.co.uk"), site_domain="alpha.co.uk")
        st_a.enqueue_job("alpha.co.uk", ["research"])
        st_a.close()

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc2, 0)
        queued = json.loads(buf2.getvalue())
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(queued["queued_jobs"], 1)
        self.assertEqual(queued["external_api_calls"], 0)
        self.assertTrue(db_dsn_like)

    def test_s13_poll_queue_does_not_swallow_schema_errors(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        st = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        st.db.execute("DROP TABLE job_runs")
        st.db.commit()
        st.close()

        with mock.patch("search_silo.store.SCHEMA", ""), \
             mock.patch.object(Store, "_init_sqlite_migrations"), \
             mock.patch.object(jobs, "ensure_job_runs_table"):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "error")
        self.assertIn("job_runs", payload["detail"])


class TestRobotsRegexL10(unittest.TestCase):
    def test_l10_robots_regex_edge_cases(self):
        robots = (
            "User-agent: Googlebot-News\r\n"
            "Disallow: /\r\n\r\n"
            "User-agent:Googlebot\r\n"
            "Allow: /\r\n\r\n"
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
        self.assertTrue(bots["Googlebot"]["named_in_robots"])
        self.assertTrue(bots["Claude-SearchBot"]["named_in_robots"])
        self.assertFalse(bots["PerplexityBot"]["named_in_robots"])

        # Confirm Googlebot-News alone does NOT match Googlebot
        robots_news_only = "User-agent: Googlebot-News\nDisallow: /\n"
        page_audit.FETCH = lambda url: (200, robots_news_only, url) if url.endswith("/robots.txt") else (404, "", url)
        try:
            res2 = ai_visibility.ai_crawler_access("example.com")
        finally:
            page_audit.FETCH = orig_fetch
        bots2 = {b["bot"]: b for b in res2["bots"]}
        self.assertFalse(bots2["Googlebot"]["named_in_robots"])


if __name__ == "__main__":
    unittest.main()
