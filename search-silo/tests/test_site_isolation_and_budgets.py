"""Regression tests for S4 (cross-site isolation), S9 (atomic budgets & global caps),
S10 (GCS upload no-redirect), L10 (robots.txt regex), and S13 (--poll-queue).
"""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)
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

    def test_s4_review_repro_alpha_vs_bravo_zero_cross_site_urls(self):
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            # Exact S4 repro: bravo saves SERP for "roofing"
            bravo.add_keywords(["roofing", "solar panels"], "gb", "research")
            bravo.save_serp(
                SerpResponse(
                    "google",
                    "serper",
                    "roofing",
                    items=[SerpItem(1, "Bravo Rival", "https://bravo-rival.example/x")],
                    extras={"people_also_ask": ["Bravo PAA?"], "related_searches": ["bravo related"]},
                ),
                "gb",
            )
            bravo.save_ai_answer(
                "roofing",
                "perplexity",
                "perplexity",
                "ok",
                "Bravo AI answer",
                ["https://bravo-ai.example/y"],
                "bravo.co.uk",
            )
            bravo.save_serp_features(
                {"query": "roofing", "ai_overview": {"present": True, "own_cited": True},
                 "organic_own_position": 1},
                "gb",
            )
            bravo.save_volumes(
                [{"keyword": "roofing", "source": "dataforseo", "avg_monthly_searches": 8800}],
                "gb",
            )
            bravo.save_owned(
                "sc-domain:bravo.co.uk",
                "gsc",
                [MetricRow({"query": "roofing", "page": "https://bravo.co.uk/roofing"}, 42, 500, 0.084, 3.0)],
                "2026-12-01",
                "2026-12-28",
            )

            # Alpha saves its own keyword "plumbing" and also tracks "roofing"
            alpha.add_keywords(["plumbing", "roofing"], "gb", "research")
            alpha.save_serp(
                SerpResponse(
                    "google",
                    "serper",
                    "plumbing",
                    items=[SerpItem(1, "Alpha Rival", "https://alpha-rival.example/a"),
                           SerpItem(2, "Alpha Own", "https://alpha.co.uk/plumbing")],
                    extras={"people_also_ask": ["Alpha PAA?"], "related_searches": ["alpha related"]},
                ),
                "gb",
            )
            alpha.save_ai_answer(
                "plumbing",
                "perplexity",
                "perplexity",
                "ok",
                "Alpha AI answer",
                ["https://alpha-ai.example/b", "https://alpha.co.uk/plumbing"],
                "alpha.co.uk",
            )
            alpha.save_serp_features(
                {"query": "plumbing", "ai_overview": {"present": False, "own_cited": False},
                 "organic_own_position": 2},
                "gb",
            )
            alpha.save_volumes(
                [{"keyword": "plumbing", "source": "dataforseo", "avg_monthly_searches": 320}],
                "gb",
            )
            alpha.save_owned(
                "sc-domain:alpha.co.uk",
                "gsc",
                [MetricRow({"query": "plumbing", "page": "https://alpha.co.uk/plumbing"}, 12, 200, 0.06, 2.0)],
                "2026-12-01",
                "2026-12-28",
            )

            # Brief for "roofing" on alpha MUST return zero cross-site URLs/citations/GSC
            brief = export_brief.keyword_brief(alpha, "roofing", "alpha.co.uk")
            self.assertEqual(brief["serp"]["engines"], {})
            self.assertFalse(brief["data_completeness"]["serp"])
            self.assertEqual(brief["ai_citations"], {})
            self.assertIsNone(brief["own"]["search_console"])
            self.assertNotIn("bravo-rival.example", json.dumps(brief))
            self.assertNotIn("bravo-ai.example", json.dumps(brief))

            # Explicit site_domain threading on unscoped Store works identically
            unscoped = Store(self.db_path)
            try:
                self.assertEqual(unscoped.all_keywords("gb", site_domain="alpha.co.uk"), ["plumbing", "roofing"])
                self.assertEqual(unscoped.all_keywords("gb", site_domain="bravo.co.uk"), ["roofing", "solar panels"])
                self.assertEqual(
                    export_brief._choose_country(unscoped, "roofing", None, site_domain="alpha.co.uk"),
                    (None, []),
                )
                self.assertEqual(
                    export_brief._serp_state(unscoped, "roofing", "gb", site_domain="alpha.co.uk"),
                    ({}, {}),
                )
                brief_scoped = export_brief.keyword_brief(
                    unscoped, "roofing", "alpha.co.uk", site_domain="alpha.co.uk"
                )
                self.assertEqual(brief_scoped["serp"]["engines"], {})

                rep_alpha = ai_visibility.citation_report(unscoped, "alpha.co.uk", site_domain="alpha.co.uk")
                self.assertEqual(
                    {d["domain"] for d in rep_alpha["engines"]["perplexity"]["most_cited_domains"]},
                    {"alpha-ai.example", "alpha.co.uk"},
                )

                out_dir = os.path.join(self.tmp, "briefs_alpha")
                exp = export_brief.export_briefs(
                    unscoped, "alpha.co.uk", out_dir, site_domain="alpha.co.uk"
                )
                self.assertEqual(exp["briefs"], 1)
                self.assertEqual(sorted(os.listdir(out_dir)), ["index.json", "plumbing.json"])
            finally:
                unscoped.close()
        finally:
            alpha.close()
            bravo.close()

    def test_latest_snapshot_ids_never_pulls_unscoped_or_other_site_rows(self):
        legacy = Store(self.db_path)
        alpha = Store(self.db_path, site_domain="alpha.co.uk")
        bravo = Store(self.db_path, site_domain="bravo.co.uk")
        try:
            legacy.save_serp(
                SerpResponse("google", "serper", "roofing", items=[SerpItem(1, "Legacy", "https://legacy.example/1")]),
                "gb",
            )
            bravo.save_serp(
                SerpResponse("google", "serper", "roofing", items=[SerpItem(1, "Bravo", "https://bravo.example/1")]),
                "gb",
            )
            self.assertEqual(alpha.latest_snapshot_ids(), [])
            self.assertEqual(len(bravo.latest_snapshot_ids()), 1)
            # Legacy unscoped mode still sees all snapshots for backward compatibility
            self.assertGreaterEqual(len(legacy.latest_snapshot_ids()), 1)
        finally:
            legacy.close()
            alpha.close()
            bravo.close()


class TestAtomicBudgetS9(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "budget.db")
        self.saved = {
            k: os.environ.pop(k, None)
            for k in (
                "SEARCH_SILO_GLOBAL_DAILY_BUDGET",
                "SEARCH_SILO_GLOBAL_DAILY_CAP",
                "SEARCH_SILO_GLOBAL_MONTHLY_CAP",
                "SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD",
                "GLOBAL_DAILY_BUDGET_USD",
            )
        }

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_threads_cannot_race_past_site_cap(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        st0 = Store(self.db_path, site_domain="alpha.co.uk")
        st0.set_daily_budget_cap("brave", 5, site_domain="alpha.co.uk")
        st0.close()

        n_threads = 16
        barrier = threading.Barrier(n_threads)

        def worker(_idx: int) -> bool:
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

    def test_global_daily_budget_env_var_across_arbitrary_domains(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET"] = "6"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        st0 = Store(self.db_path)
        st0.close()

        n_threads = 14
        barrier = threading.Barrier(n_threads)

        def worker(i: int) -> bool:
            st = Store(self.db_path, site_domain=f"arbitrary-{i}.co.uk")
            try:
                barrier.wait(timeout=5)
                ok, _ = st.check_and_consume_budget("serper", calls=1, default_cap=500)
                return ok
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(worker, range(n_threads)))

        self.assertEqual(sum(1 for r in results if r), 6)

    def test_global_site_domain_cap_enforced_and_rolls_back_site_row(self):
        os.environ["SEARCH_SILO_GLOBAL_DAILY_BUDGET"] = "0"
        os.environ["SEARCH_SILO_GLOBAL_MONTHLY_CAP"] = "0"
        st0 = Store(self.db_path)
        st0.set_daily_budget_cap("_all", 3, site_domain="__global__")
        st0.close()

        st_a = Store(self.db_path, site_domain="site-a.co.uk")
        st_b = Store(self.db_path, site_domain="site-b.co.uk")
        st_c = Store(self.db_path, site_domain="site-c.co.uk")
        try:
            self.assertTrue(st_a.check_and_consume_budget("brave", calls=2)[0])
            self.assertTrue(st_b.check_and_consume_budget("serper", calls=1)[0])
            ok, info = st_c.check_and_consume_budget("gemini_vertex", calls=1)
            self.assertFalse(ok)
            self.assertEqual(info["global_cap_exceeded"], "all")
            c_rows = st_c.query(
                "SELECT calls_used FROM site_api_budgets WHERE site_domain='site-c.co.uk' AND provider='gemini_vertex'"
            )
            self.assertEqual(sum(r["calls_used"] for r in c_rows), 0)
        finally:
            st_a.close()
            st_b.close()
            st_c.close()


class TestRobotsRegexL10(unittest.TestCase):
    def test_robots_user_agent_exact_token_and_spacing(self):
        robots = (
            "User-agent: Googlebot-News\n"
            "Disallow: /\n\n"
            "User-agent:Googlebot\n"
            "Allow: /\n\n"
            "  user-agent :  claude-searchbot  # search bot\n"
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

        # Now ensure Googlebot-News alone does NOT match Googlebot
        robots_news_only = "User-agent: Googlebot-News\nDisallow: /\n"
        page_audit.FETCH = lambda url: (200, robots_news_only, url) if url.endswith("/robots.txt") else (404, "", url)
        try:
            res2 = ai_visibility.ai_crawler_access("example.com")
        finally:
            page_audit.FETCH = orig_fetch
        bots2 = {b["bot"]: b for b in res2["bots"]}
        self.assertFalse(bots2["Googlebot"]["named_in_robots"])


class TestGcsUploadNoRedirectS10(unittest.TestCase):
    def test_gcs_upload_refuses_redirects(self):
        handler = export_brief._NoRedirectHandler()
        req = urllib.request.Request("https://storage.googleapis.com/upload/test", method="POST")
        for code in (301, 302, 303, 307, 308):
            self.assertIsNone(handler.redirect_request(req, None, code, "Redirect", {}, "https://evil.example/leak"))

        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "bkt", "GCS_BRIEF_UPLOAD": "1"}), \
             mock.patch.object(export_brief.auth, "google_access_token", return_value="secret-tok"), \
             mock.patch.object(
                 export_brief.http, "no_redirect_urlopen",
                 side_effect=urllib.error.HTTPError("https://storage.googleapis.com/...", 302, "Found", {}, None),
             ) as m_open:
            self.assertFalse(export_brief._maybe_upload_gcs("example.com", "kw.json", b"{}"))
            m_open.assert_called_once()


class TestPollQueueS13(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_poll_queue_idle_queued_and_error_not_swallowed(self):
        cfg_path = os.path.join(self.tmp, "sites.json")
        db_base = os.path.join(self.tmp, "silo.db")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump({"db": db_base, "sites": [{"domain": "example.com"}]}, fh)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc, 0)
        idle = json.loads(buf.getvalue())
        self.assertEqual(idle["status"], "idle")
        self.assertEqual(idle["queued_jobs"], 0)
        self.assertEqual(idle["external_api_calls"], 0)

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
        queued = json.loads(buf2.getvalue())
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(queued["queued_jobs"], 1)
        self.assertEqual(queued["external_api_calls"], 0)

        # Drop job_runs and bypass auto-creation to verify schema errors are NOT swallowed
        st2 = Store(jobs.db_path_for(db_base, "example.com"), site_domain="example.com")
        st2.db.execute("DROP TABLE job_runs")
        st2.db.commit()
        st2.close()

        buf3 = io.StringIO()
        with mock.patch("search_silo.store.SCHEMA", ""), \
             mock.patch.object(Store, "_init_sqlite_migrations"), \
             mock.patch.object(jobs, "ensure_job_runs_table"), \
             contextlib.redirect_stdout(buf3):
            rc3 = jobs.main(["--config", cfg_path, "--poll-queue"])
        self.assertEqual(rc3, 1)
        err = json.loads(buf3.getvalue())
        self.assertEqual(err["status"], "error")
        self.assertIn("job_runs", err["detail"])


if __name__ == "__main__":
    unittest.main()
