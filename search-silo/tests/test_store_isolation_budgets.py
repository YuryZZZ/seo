"""Tests for S4 (multi-tenant store isolation), S9 (atomic budgets & global USD cap),
S10 (export_brief GCS no-redirect), and L10 (robots.txt User-agent regex)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import http.server
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from search_silo import ai_visibility, auth, export_brief, page_audit
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER, Store


class StoreIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "shared.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cross_site_isolation_serp_keywords_features_volumes_owned_ai_and_briefs(self):
        a = Store(self.db_path, site_domain="alpha.co.uk")
        b = Store(self.db_path, site_domain="bravo.co.uk")
        unscoped = Store(self.db_path)
        try:
            # Keywords isolated per site_domain (same keyword+country allowed on both)
            a.add_keywords(["alpha kw", "shared kw"], "gb", "manual")
            b.add_keywords(["bravo kw", "shared kw"], "gb", "manual")
            unscoped.add_keywords(["legacy kw"], "gb", "manual")

            self.assertEqual(a.all_keywords("gb"), ["alpha kw", "shared kw"])
            self.assertEqual(b.all_keywords("gb"), ["bravo kw", "shared kw"])
            self.assertEqual(a.all_keywords(), ["alpha kw", "shared kw"])
            self.assertEqual(b.all_keywords(), ["bravo kw", "shared kw"])

            # SERPs + latest_snapshot_ids: unscoped '' and bravo rows must NOT leak into alpha
            unscoped.save_serp(
                SerpResponse("google", "serper", "legacy kw",
                             items=[SerpItem(1, "Legacy", "https://legacy.example/x")]),
                "gb",
            )
            b.save_serp(
                SerpResponse("google", "serper", "roofing",
                             items=[SerpItem(1, "Bravo", "https://bravo-rival.example/x")],
                             extras={"people_also_ask": ["How much?"], "related_searches": ["roofing uk"]}),
                "gb",
            )
            self.assertEqual(a.latest_snapshot_ids(), [])
            self.assertEqual(len(b.latest_snapshot_ids()), 1)
            # Single-site backwards compatibility when site_domain == ""
            self.assertEqual(len(unscoped.latest_snapshot_ids()), 2)

            # SERP features isolated
            b.save_serp_features(
                {"query": "roofing", "ai_overview": {"present": True, "own_cited": True},
                 "featured_snippet": {"domain": "bravo.co.uk"}, "organic_own_position": 2},
                "gb",
            )
            self.assertEqual(a.latest_serp_features("gb"), [])
            self.assertEqual(len(b.latest_serp_features("gb")), 1)

            # Volumes isolated (same keyword+country+source holds distinct values per site)
            a.save_volumes([{"keyword": "shared kw", "source": "dfs", "avg_monthly_searches": 111}], "gb")
            b.save_volumes([{"keyword": "shared kw", "source": "dfs", "avg_monthly_searches": 999}], "gb")
            self.assertEqual([r["avg_monthly_searches"] for r in a.get_volumes("gb")], [111])
            self.assertEqual([r["avg_monthly_searches"] for r in b.get_volumes("gb")], [999])

            # Owned metrics isolated (even if site string overlaps, site_domain isolates rows)
            b.save_owned("sc-domain:alpha.co.uk", "gsc", [
                MetricRow(keys={"query": "roofing", "page": "https://alpha.co.uk/"},
                          clicks=42, impressions=420, ctr=0.1, position=3),
            ], "2026-11-01", "2026-11-30")
            self.assertEqual(a.get_owned_metrics("gsc"), [])
            self.assertEqual(len(b.get_owned_metrics("gsc")), 1)

            # AI answers isolated in both export_brief and ai_visibility.citation_report
            b.save_ai_answer("roofing", "perplexity", "perplexity", "ok", "Bravo answer",
                             ["https://bravo-rival.example/a", "https://bravo.co.uk/b"], "bravo.co.uk")
            rep_a = ai_visibility.citation_report(a, "alpha.co.uk")
            self.assertEqual(rep_a["engines"], {})
            rep_b = ai_visibility.citation_report(b, "bravo.co.uk")
            self.assertIn("perplexity", rep_b["engines"])

            # export_brief._choose_country, _serp_state, keyword_brief, export_briefs never leak bravo into alpha
            self.assertEqual(export_brief._choose_country(a, "roofing", None), (None, []))
            self.assertEqual(export_brief._serp_state(a, "roofing", "gb"), ({}, {}))

            brief_a = export_brief.keyword_brief(a, "roofing", "alpha.co.uk")
            self.assertEqual(brief_a["serp"]["engines"], {})
            self.assertEqual(brief_a["ai_citations"], {})
            self.assertIsNone(brief_a["own"]["search_console"])
            self.assertFalse(brief_a["data_completeness"]["serp"])

            out_a = os.path.join(self.tmp, "briefs_a")
            res_a = export_brief.export_briefs(a, "alpha.co.uk", out_a)
            self.assertEqual(res_a["briefs"], 0)
        finally:
            a.close()
            b.close()
            unscoped.close()

    def test_legacy_sqlite_migration_adds_site_domain_and_rebuilds_pk(self):
        legacy_db = os.path.join(self.tmp, "legacy.db")
        con = sqlite3.connect(legacy_db)
        con.executescript(
            """
            CREATE TABLE keywords (
              keyword TEXT NOT NULL, country TEXT NOT NULL DEFAULT 'gb', source TEXT NOT NULL,
              added_at TEXT NOT NULL, PRIMARY KEY (keyword, country));
            CREATE TABLE keyword_volumes (
              keyword TEXT NOT NULL, country TEXT NOT NULL, source TEXT NOT NULL, avg_monthly_searches INTEGER,
              competition TEXT, cpc REAL, monthly_json TEXT, fetched_at TEXT NOT NULL,
              PRIMARY KEY (keyword, country, source));
            CREATE TABLE owned_metrics (
              id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, source TEXT NOT NULL,
              start_date TEXT, end_date TEXT, query TEXT, page TEXT, date TEXT,
              clicks REAL, impressions REAL, ctr REAL, position REAL, pulled_at TEXT NOT NULL);
            INSERT INTO keywords VALUES ('roofing', 'gb', 'legacy', '2026-01-01T00:00:00+00:00');
            INSERT INTO keyword_volumes VALUES ('roofing', 'gb', 'dfs', 500, 'LOW', 1.5, '[]', '2026-01-01T00:00:00+00:00');
            """
        )
        con.commit()
        con.close()

        a = Store(legacy_db, site_domain="alpha.co.uk")
        b = Store(legacy_db, site_domain="bravo.co.uk")
        unscoped = Store(legacy_db)
        try:
            # Legacy unscoped rows stay intact for unscoped Store, invisible to scoped alpha/bravo
            self.assertEqual(unscoped.all_keywords("gb"), ["roofing"])
            self.assertEqual(a.all_keywords("gb"), [])
            # Multi-tenant writes of same keyword+country succeed because PK was migrated
            a.add_keywords(["roofing"], "gb", "test")
            b.add_keywords(["roofing"], "gb", "test")
            self.assertEqual(a.all_keywords("gb"), ["roofing"])
            self.assertEqual(b.all_keywords("gb"), ["roofing"])

            a.save_volumes([{"keyword": "roofing", "source": "dfs", "avg_monthly_searches": 100}], "gb")
            b.save_volumes([{"keyword": "roofing", "source": "dfs", "avg_monthly_searches": 200}], "gb")
            self.assertEqual([r["avg_monthly_searches"] for r in a.get_volumes("gb")], [100])
            self.assertEqual([r["avg_monthly_searches"] for r in b.get_volumes("gb")], [200])
        finally:
            a.close()
            b.close()
            unscoped.close()


class AtomicBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "budgets.db")
        self.saved_env = {
            k: os.environ.get(k)
            for k in ("GLOBAL_DAILY_BUDGET_USD", "SEARCH_SILO_GLOBAL_DAILY_CAP", "SEARCH_SILO_GLOBAL_MONTHLY_CAP")
        }
        os.environ.pop("GLOBAL_DAILY_BUDGET_USD", None)
        os.environ.pop("SEARCH_SILO_GLOBAL_DAILY_CAP", None)
        os.environ.pop("SEARCH_SILO_GLOBAL_MONTHLY_CAP", None)

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_requests_never_exceed_daily_cap(self):
        st = Store(self.db_path, site_domain="alpha.co.uk")
        st.set_daily_budget_cap("brave", 5, site_domain="alpha.co.uk")
        st.close()

        stores = [Store(self.db_path, site_domain="alpha.co.uk") for _ in range(10)]
        barrier = threading.Barrier(len(stores))

        def worker(s: Store):
            barrier.wait(timeout=30)
            ok, _ = s.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk")
            return ok

        try:
            with ThreadPoolExecutor(max_workers=len(stores)) as pool:
                results = list(pool.map(worker, stores))
        finally:
            for s in stores:
                s.close()

        self.assertEqual(sum(1 for r in results if r), 5)
        self.assertEqual(sum(1 for r in results if not r), 5)

        verify = Store(self.db_path, site_domain="alpha.co.uk")
        try:
            ok_after, info_after = verify.check_and_consume_budget("brave", calls=1, site_domain="alpha.co.uk")
            self.assertFalse(ok_after)
            self.assertEqual(info_after["calls_used"], 5)
            self.assertEqual(info_after["daily_cap"], 5)
        finally:
            verify.close()

    def test_global_daily_budget_usd_enforced_atomically_under_reserved_global_row(self):
        # Cost of "serpapi" is $0.01/call -> $0.03 allows exactly 3 calls across ALL sites
        os.environ["GLOBAL_DAILY_BUDGET_USD"] = "0.03"
        a = Store(self.db_path, site_domain="alpha.co.uk")
        b = Store(self.db_path, site_domain="bravo.co.uk")
        c = Store(self.db_path, site_domain="charlie.co.uk")
        try:
            ok1, info1 = a.check_and_consume_budget("serpapi", calls=1)
            ok2, _ = b.check_and_consume_budget("serpapi", calls=1)
            ok3, info3 = c.check_and_consume_budget("serpapi", calls=1)
            self.assertTrue(ok1)
            self.assertTrue(ok2)
            self.assertTrue(ok3)
            self.assertAlmostEqual(info1["global_spend_usd"], 0.01, places=6)
            self.assertAlmostEqual(info3["global_spend_usd"], 0.03, places=6)

            # 4th call on a fresh domain must fail AND roll back d's own per-site counter to 0
            d = Store(self.db_path, site_domain="delta.co.uk")
            try:
                ok4, info4 = d.check_and_consume_budget("serpapi", calls=1)
                self.assertFalse(ok4)
                self.assertEqual(info4.get("global_cap_exceeded"), "usd")
                self.assertEqual(info4["calls_used"], 0)
            finally:
                d.close()

            rows = a.query(
                "SELECT site_domain, provider, calls_used, daily_cap FROM site_api_budgets "
                "WHERE site_domain=? AND provider=?",
                (GLOBAL_BUDGET_SITE, GLOBAL_USD_PROVIDER),
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["calls_used"], 30000)
            self.assertEqual(rows[0]["daily_cap"], 30000)

            budgets_a = a.list_budgets_today("alpha.co.uk")
            self.assertTrue(any(r["site_domain"] == GLOBAL_BUDGET_SITE for r in budgets_a))
        finally:
            a.close()
            b.close()
            c.close()

    def test_concurrent_multi_site_race_cannot_exceed_global_daily_budget_usd(self):
        os.environ["GLOBAL_DAILY_BUDGET_USD"] = "0.05"
        stores = [Store(self.db_path, site_domain=f"site{i}.co.uk") for i in range(10)]
        barrier = threading.Barrier(len(stores))

        def worker(s: Store):
            barrier.wait(timeout=30)
            ok, _ = s.check_and_consume_budget("serpapi", calls=1)
            return ok

        try:
            with ThreadPoolExecutor(max_workers=len(stores)) as pool:
                results = list(pool.map(worker, stores))
        finally:
            for s in stores:
                s.close()

        self.assertEqual(sum(1 for r in results if r), 5)

    def test_invalid_or_zero_global_daily_budget_usd_fails_closed(self):
        st = Store(os.path.join(self.tmp, "fail_closed.db"), site_domain="alpha.co.uk")
        try:
            for bad in ("0", "-5", "not-a-number"):
                with self.subTest(val=bad):
                    os.environ["GLOBAL_DAILY_BUDGET_USD"] = bad
                    ok, info = st.check_and_consume_budget("serper", calls=1)
                    self.assertFalse(ok)
                    self.assertEqual(info.get("global_cap_exceeded"), "usd")
        finally:
            st.close()


class GcsUploadNoRedirectTests(unittest.TestCase):
    def test_gcs_upload_refuses_redirects_and_never_forwards_bearer_token(self):
        received_on_target: list[dict] = []

        class TargetHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                received_on_target.append({"path": self.path, "auth": self.headers.get("Authorization")})
                self.send_response(200)
                self.end_headers()

            def do_GET(self):
                received_on_target.append({"path": self.path, "auth": self.headers.get("Authorization")})
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        target_srv = http.server.HTTPServer(("127.0.0.1", 0), TargetHandler)
        target_port = target_srv.server_address[1]

        class RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{target_port}/steal-token")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        redir_srv = http.server.HTTPServer(("127.0.0.1", 0), RedirectHandler)
        redir_port = redir_srv.server_address[1]

        t1 = threading.Thread(target=target_srv.serve_forever, daemon=True)
        t2 = threading.Thread(target=redir_srv.serve_forever, daemon=True)
        t1.start()
        t2.start()

        try:
            self.assertIsNone(
                export_brief._NoRedirectHandler().redirect_request(None, None, 302, "Found", {}, "https://evil.example/")
            )

            # Intercept urllib.request.Request only to redirect the GCS host to our local 302 server,
            # while still executing export_brief's real no-redirect opener end-to-end.
            orig_request = export_brief.urllib.request.Request

            def local_req(url, data=None, headers=None, method=None):
                local_url = f"http://127.0.0.1:{redir_port}/upload"
                return orig_request(local_url, data=data, headers=headers or {}, method=method)

            with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
                 mock.patch.object(auth, "google_access_token", return_value="secret-gcs-bearer"), \
                 mock.patch.object(export_brief.urllib.request, "Request", side_effect=local_req):
                ok = export_brief._maybe_upload_gcs("alpha.co.uk", "brief.json", b'{"ok":true}')

            self.assertFalse(ok)
            self.assertEqual(received_on_target, [])
        finally:
            redir_srv.shutdown()
            redir_srv.server_close()
            target_srv.shutdown()
            target_srv.server_close()


class RobotsTxtRegexTests(unittest.TestCase):
    def test_named_in_robots_exact_token_and_whitespace(self):
        robots_txt = (
            "User-agent: Googlebot-News\r\n"
            "Disallow: /\r\n\r\n"
            "# User-agent: PerplexityBot\r\n"
            "User-agent:GPTBot\n"
            "Disallow: /\n\n"
            "  user-agent :  Bingbot  # search crawler\n"
            "Allow: /\n"
        )
        with mock.patch.object(page_audit, "FETCH", return_value=(200, robots_txt, "https://site.example/robots.txt")), \
             mock.patch.object(ai_visibility, "check_llms_txt", return_value={"llms_txt": False}):
            res = ai_visibility.ai_crawler_access("site.example")

        bots = {b["bot"]: b for b in res["bots"]}
        self.assertFalse(bots["Googlebot"]["named_in_robots"], "Googlebot must not match Googlebot-News")
        self.assertFalse(bots["PerplexityBot"]["named_in_robots"], "Commented User-agent must not match")
        self.assertTrue(bots["GPTBot"]["named_in_robots"], "User-agent:GPTBot without space must match")
        self.assertTrue(bots["Bingbot"]["named_in_robots"], "Case-insensitive + trailing comment must match")

        robots_with_googlebot = "User-agent:Googlebot\nAllow: /\n"
        with mock.patch.object(page_audit, "FETCH", return_value=(200, robots_with_googlebot, "https://site.example/robots.txt")), \
             mock.patch.object(ai_visibility, "check_llms_txt", return_value={"llms_txt": False}):
            res2 = ai_visibility.ai_crawler_access("site.example")
        bots2 = {b["bot"]: b for b in res2["bots"]}
        self.assertTrue(bots2["Googlebot"]["named_in_robots"])


if __name__ == "__main__":
    unittest.main()
