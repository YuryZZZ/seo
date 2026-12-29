"""Regression tests for M3 plain CLI site isolation and selfcheck CLI behavior. Offline."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from search_silo import cli, http, page_audit
from search_silo.providers import gsc as gsc_mod
from search_silo.store import Store

ENV_KEYS = [
    "SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
    "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY", "PERPLEXITY_API_KEY",
    "OPENAI_API_KEY", "GEMINI_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID", "SEARCH_SILO_DB", "DATABASE_URL",
]

PAGE = (
    "<html><head><title>Guide</title><meta name='description' content='Desc'></head>"
    "<body><h1>Guide</h1><h2>Costs</h2><h2>Steps</h2><p>" + "word " * 320 + "</p></body></html>"
)


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.routes = {}

    def __call__(self, method, url, headers, body, timeout):
        parsed_body = json.loads(body) if body else None
        self.calls.append({"method": method, "url": url, "headers": headers, "body": parsed_body})
        for key, resp in self.routes.items():
            if key in url:
                status, payload = resp(self.calls[-1]) if callable(resp) else resp
                return status, json.dumps(payload).encode()
        return 404, b"{}"


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.fake = FakeTransport()
        self._hooks = (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.allowed_by_robots, gsc_mod.google_access_token)
        http.TRANSPORT = self.fake
        http.SLEEP = lambda s: None
        page_audit.FETCH = lambda url: (200, PAGE, url)
        page_audit.allowed_by_robots = lambda url: True
        gsc_mod.google_access_token = lambda scopes: "test-token"
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tearDown(self):
        (http.TRANSPORT, http.SLEEP, page_audit.FETCH, page_audit.allowed_by_robots, gsc_mod.google_access_token) = self._hooks
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()


class TestCliSiteIsolation(Base):
    def test_research_report_briefs_and_html_do_not_mix_sites(self):
        os.environ["SERPER_API_KEY"] = "k-serper"

        def serper_resp(call):
            q = call["body"]["q"]
            if "alpha" in q:
                return 200, {"organic": [
                    {"position": 1, "title": "Rival A", "link": "https://rival-a.example/p"},
                    {"position": 3, "title": "Alpha", "link": "https://alpha.example/p"},
                ]}
            return 200, {"organic": [
                {"position": 1, "title": "Rival B", "link": "https://rival-b.example/p"},
                {"position": 2, "title": "Beta", "link": "https://beta.example/p"},
            ]}

        self.fake.routes["google.serper.dev"] = serper_resp
        base_db = os.path.join(self.tmp, "silo.db")

        code1, out1, _ = self.run_cli([
            "--db", base_db, "research", "--own-domain", "alpha.example",
            "--keyword", "alpha roof", "--engines", "google", "--no-audit",
        ])
        code2, out2, _ = self.run_cli([
            "--db", base_db, "research", "--own-domain", "beta.example",
            "--keyword", "beta floor", "--engines", "google", "--no-audit",
        ])
        self.assertEqual((code1, code2), (0, 0))
        self.assertEqual(json.loads(out1)["urls_found"], 2)
        self.assertEqual(json.loads(out2)["urls_found"], 2)

        self.assertFalse(os.path.exists(base_db))
        alpha_db = os.path.join(self.tmp, "silo.alpha.example.db")
        beta_db = os.path.join(self.tmp, "silo.beta.example.db")
        self.assertTrue(os.path.exists(alpha_db))
        self.assertTrue(os.path.exists(beta_db))

        # Report for alpha must contain only alpha's keywords/domains.
        code_rep, rep_text, _ = self.run_cli(["--db", base_db, "report", "--own-domain", "alpha.example"])
        self.assertEqual(code_rep, 0)
        rep = json.loads(rep_text)
        self.assertEqual([g["keyword"] for g in rep["keyword_gaps"]], ["alpha roof"])
        self.assertEqual({r["domain"] for r in rep["leaderboard"]}, {"alpha.example", "rival-a.example"})

        # Export briefs for alpha must not export beta's keywords.
        briefs_dir = os.path.join(self.tmp, "briefs_alpha")
        code_eb, eb_text, _ = self.run_cli([
            "--db", base_db, "export-briefs", "--own-domain", "alpha.example", "--out", briefs_dir,
        ])
        self.assertEqual(code_eb, 0)
        self.assertEqual(json.loads(eb_text)["briefs"], 1)
        with open(os.path.join(briefs_dir, "index.json"), encoding="utf-8") as fh:
            idx = json.load(fh)
        self.assertEqual([e["keyword"] for e in idx], ["alpha roof"])

        # HTML report for beta must not mention alpha.
        html_out = os.path.join(self.tmp, "beta.html")
        code_hr, _, _ = self.run_cli([
            "--db", base_db, "html-report", "--own-domain", "beta.example", "--out", html_out,
        ])
        self.assertEqual(code_hr, 0)
        with open(html_out, encoding="utf-8") as fh:
            html_doc = fh.read()
        self.assertIn("beta floor", html_doc)
        self.assertNotIn("alpha roof", html_doc)
        self.assertNotIn("rival-a.example", html_doc)

    def test_ai_citations_and_ai_report_are_isolated_per_site(self):
        os.environ["PERPLEXITY_API_KEY"] = "k-pplx"

        def pplx_resp(call):
            q = call["body"]["messages"][0]["content"]
            if "alpha" in q:
                return 200, {"choices": [{"message": {"content": "ans"}}], "citations": ["https://alpha.example/a", "https://cited-a.example/x"]}
            return 200, {"choices": [{"message": {"content": "ans"}}], "citations": ["https://beta.example/b", "https://cited-b.example/y"]}

        self.fake.routes["api.perplexity.ai"] = pplx_resp
        base_db = os.path.join(self.tmp, "silo.db")

        self.assertEqual(self.run_cli(["--db", base_db, "ai-citations", "--own-domain", "alpha.example", "--keyword", "alpha query"])[0], 0)
        self.assertEqual(self.run_cli(["--db", base_db, "ai-citations", "--own-domain", "beta.example", "--keyword", "beta query"])[0], 0)

        code, out, _ = self.run_cli(["--db", base_db, "ai-report", "--own-domain", "alpha.example"])
        self.assertEqual(code, 0)
        rep = json.loads(out)["engines"]["perplexity"]
        self.assertEqual(rep["queries"], 1)
        cited = {d["domain"] for d in rep["most_cited_domains"]}
        self.assertEqual(cited, {"alpha.example", "cited-a.example"})

    def test_volumes_and_serp_features_only_read_own_site_keywords(self):
        os.environ["DATAFORSEO_LOGIN"] = "u"
        os.environ["DATAFORSEO_PASSWORD"] = "p"
        os.environ["SERPAPI_KEY"] = "s"

        base_db = os.path.join(self.tmp, "silo.db")
        with contextlib.closing(Store(os.path.join(self.tmp, "silo.alpha.example.db"), site_domain="alpha.example")) as sa:
            sa.add_keywords(["alpha kw"], "gb", "test")
        with contextlib.closing(Store(os.path.join(self.tmp, "silo.beta.example.db"), site_domain="beta.example")) as sb:
            sb.add_keywords(["beta kw"], "gb", "test")

        self.fake.routes["search_volume/live"] = (200, {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [
            {"keyword": "alpha kw", "search_volume": 500, "competition": "LOW", "cpc": 1.0, "monthly_searches": []}
        ]}]})
        code_v, out_v, _ = self.run_cli(["--db", base_db, "volumes", "--own-domain", "alpha.example"])
        self.assertEqual(code_v, 0)
        self.assertEqual(json.loads(out_v)["requested"], 1)
        dfs_body = self.fake.calls[-1]["body"]
        self.assertEqual(dfs_body[0]["keywords"], ["alpha kw"])

        self.fake.routes["serpapi.com"] = (200, {"organic_results": [{"position": 1, "link": "https://alpha.example/p", "title": "t"}]})
        code_sf, out_sf, _ = self.run_cli(["--db", base_db, "serp-features", "--own-domain", "alpha.example"])
        self.assertEqual(code_sf, 0)
        self.assertEqual(json.loads(out_sf)["checked"], 1)
        self.assertIn("alpha+kw", self.fake.calls[-1]["url"])

    def test_serp_save_requires_own_domain_and_isolates_snapshot(self):
        os.environ["SERPER_API_KEY"] = "k-serper"
        self.fake.routes["google.serper.dev"] = (200, {"organic": [{"position": 1, "title": "A", "link": "https://alpha.example/"}]})
        base_db = os.path.join(self.tmp, "silo.db")

        # Without --save, --own-domain is not required.
        code_ro, _, _ = self.run_cli(["serp", "hello", "--engines", "google"])
        self.assertEqual(code_ro, 0)

        # With --save and missing --own-domain, argparse rejects before any network call.
        calls_before = len(self.fake.calls)
        with self.assertRaises(SystemExit):
            self.run_cli(["--db", base_db, "serp", "hello", "--engines", "google", "--save"])
        self.assertEqual(len(self.fake.calls), calls_before)

        code_sv, _, _ = self.run_cli([
            "--db", base_db, "serp", "hello", "--engines", "google", "--save", "--own-domain", "alpha.example",
        ])
        self.assertEqual(code_sv, 0)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "silo.alpha.example.db")))

    def test_already_scoped_db_path_not_double_suffixed_and_other_site_isolated(self):
        alpha_db = os.path.join(self.tmp, "silo.alpha.example.db")
        with contextlib.closing(Store(alpha_db, site_domain="alpha.example")) as s:
            s.add_keywords(["alpha only"], "gb", "test")

        # Inspecting alpha with its own per-site DB path reuses alpha_db directly.
        os.environ["SERPAPI_KEY"] = "s"
        self.fake.routes["serpapi.com"] = (200, {"organic_results": []})
        code, out, _ = self.run_cli(["--db", alpha_db, "serp-features", "--own-domain", "https://www.alpha.example/"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["checked"], 1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "silo.alpha.example.alpha.example.db")))

        # Passing alpha_db with beta.example must NOT read alpha's data.
        code_b, out_b, _ = self.run_cli(["--db", alpha_db, "report", "--own-domain", "beta.example"])
        self.assertEqual(code_b, 0)
        self.assertEqual(json.loads(out_b)["keyword_gaps"], [])

    def test_import_gsc_bing_and_site_audit_derive_site_db_and_reject_bad_domain(self):
        base_db = os.path.join(self.tmp, "silo.db")
        os.environ["BING_WEBMASTER_API_KEY"] = "b"
        self.fake.routes["searchAnalytics/query"] = (200, {"rows": [
            {"keys": ["alpha query", "https://alpha.example/"], "clicks": 3, "impressions": 30, "ctr": 0.1, "position": 4.0},
        ]})
        self.fake.routes["GetQueryStats"] = (200, {"d": []})
        self.fake.routes["GetPageStats"] = (200, {"d": []})

        self.assertEqual(self.run_cli(["--db", base_db, "import-gsc", "--site", "sc-domain:alpha.example", "--no-ai"])[0], 0)
        self.assertEqual(self.run_cli(["--db", base_db, "import-bing", "--site", "https://www.beta.example/"])[0], 0)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "silo.alpha.example.db")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "silo.beta.example.db")))

        # Path traversal domain fails cleanly with exit code 2 and zero HTTP calls.
        calls_before = len(self.fake.calls)
        code_bad, out_bad, _ = self.run_cli(["--db", base_db, "report", "--own-domain", "../evil"])
        self.assertEqual(code_bad, 2)
        self.assertEqual(json.loads(out_bad)["status"], "error")
        self.assertEqual(len(self.fake.calls), calls_before)

    def test_default_env_db_isolates_without_explicit_db_flag(self):
        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "default.db")
        code_a, _, _ = self.run_cli(["report", "--own-domain", "alpha.example"])
        code_b, _, _ = self.run_cli(["report", "--own-domain", "beta.example"])
        self.assertEqual((code_a, code_b), (0, 0))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "default.alpha.example.db")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "default.beta.example.db")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "default.db")))

    def test_trends_and_html_report_isolate_shared_db_and_store_strips_path(self):
        from search_silo.models import MetricRow, SerpItem, SerpResponse

        alpha_db = os.path.join(self.tmp, "silo.alpha.example.db")
        with contextlib.closing(Store(f"  {alpha_db}  ", site_domain="alpha.example")) as sa:
            self.assertEqual(sa.path, alpha_db)
            sa.add_keywords(["alpha secret kw"], "gb", "test")
            sa.save_serp(
                SerpResponse("google", "serper", "alpha secret kw",
                             items=[SerpItem(1, "Alpha", "https://alpha.example/a")]),
                "gb",
            )
            sa.save_ai_answer("alpha secret kw", "perplexity", "perplexity", "ok", "ans",
                              ["https://alpha.example/a"], "alpha.example")
            sa.save_serp_features({"query": "alpha secret kw", "ai_overview": {"present": True, "own_cited": True}}, "gb")
            sa.save_volumes([{"keyword": "alpha secret kw", "source": "dfs", "avg_monthly_searches": 777}], "gb")
            sa.save_owned("sc-domain:alpha.example", "gsc",
                          [MetricRow({"query": "alpha secret kw", "page": "https://alpha.example/a"}, 42, 420, 0.1, 2.0)],
                          "2026-11-01", "2026-11-30")

        # Passing alpha_db for beta.example must NOT leak alpha's trends or HTML report sections.
        code_tr, out_tr, _ = self.run_cli(["--db", alpha_db, "trends", "--own-domain", "beta.example"])
        self.assertEqual(code_tr, 0)
        tr = json.loads(out_tr)
        self.assertEqual(tr["rank_changes"]["rows"], [])
        self.assertEqual(tr["ai_citation_trend"]["engines"], {})
        self.assertEqual(tr["ai_overview_trend"], [])

        beta_html = os.path.join(self.tmp, "beta_only.html")
        code_hr, _, _ = self.run_cli(["--db", alpha_db, "html-report", "--own-domain", "beta.example", "--out", beta_html])
        self.assertEqual(code_hr, 0)
        with open(beta_html, encoding="utf-8") as fh:
            doc = fh.read()
        self.assertNotIn("alpha secret kw", doc)
        self.assertNotIn("42 clicks", doc)

        # Whitespace-only path falls back to SEARCH_SILO_DB (also stripped).
        fallback_db = os.path.join(self.tmp, "fallback.db")
        with mock.patch.dict(os.environ, {"SEARCH_SILO_DB": f"  {fallback_db}  "}):
            with contextlib.closing(Store("   ")) as sf:
                self.assertEqual(sf.path, fallback_db)

    def test_site_audit_save_derives_site_db(self):
        base_db = os.path.join(self.tmp, "silo.db")
        def fake_fetch(url):
            if url.endswith("/robots.txt"):
                return 200, "Sitemap: https://alpha.example/sm.xml\n", url
            if url.endswith("/sm.xml"):
                return 200, "<urlset><url><loc>https://alpha.example/p1</loc></url></urlset>", url
            return 200, PAGE, url

        page_audit.FETCH = fake_fetch
        code, out, _ = self.run_cli(["--db", base_db, "site-audit", "https://www.alpha.example/", "--save"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["audited"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "silo.alpha.example.db")))
        self.assertFalse(os.path.exists(base_db))


class TestCliSelfcheck(Base):
    def test_selfcheck_json_flag_and_exit_codes(self):
        self.fake.routes["api.duckduckgo.com"] = (200, {
            "Heading": "Python", "AbstractText": "A language.", "RelatedTopics": [{"Text": "x"}],
        })
        code, out, _ = self.run_cli(["selfcheck", "--only", "ddg", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["summary"]["fail"], 0)

        os.environ["SERPER_API_KEY"] = "k-serper"
        self.fake.routes["google.serper.dev"] = (500, {"message": "down"})
        code_fail, out_fail, _ = self.run_cli(["selfcheck", "--only", "serper", "--json"])
        self.assertEqual(code_fail, 1)
        self.assertEqual(json.loads(out_fail)["summary"]["fail"], 1)

        code_bad, out_bad, _ = self.run_cli(["selfcheck", "--only", "nonexistent_provider"])
        self.assertEqual(code_bad, 2)
        self.assertEqual(json.loads(out_bad)["status"], "error")


if __name__ == "__main__":
    unittest.main()
