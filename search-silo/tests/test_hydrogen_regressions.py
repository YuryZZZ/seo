"""Additional regression tests for REVIEW_2026-12-27 test gaps T1-T11 (offline)."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import http.server as http_server
import json
import os
import shutil
import tempfile
import threading
import types
import unittest
import urllib.request

from search_silo import (
    ai_visibility,
    auth,
    competitors,
    export_brief,
    http,
    jobs,
    page_audit,
    report_html,
    site_audit,
    trends,
)
from search_silo.errors import ProviderError
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.providers import bing as bing_mod
from search_silo.providers import gsc as gsc_mod
from search_silo.providers import keyword_volume as kv
from search_silo.providers.ai_answers import PerplexitySonar
from search_silo.providers.serp_features import SerpApiFeatures
from search_silo.registry import Registry
from search_silo.store import Store

ENV_KEYS = [
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "BRAVE_SEARCH_API_KEY",
    "BING_WEBMASTER_API_KEY",
    "GOOGLE_API_KEY",
    "INDEXNOW_KEY",
    "OPEN_PAGERANK_API_KEY",
    "PERPLEXITY_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "DATAFORSEO_LOGIN",
    "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN",
    "GOOGLE_ADS_CUSTOMER_ID",
    "SEARCH_SILO_API_TOKEN",
    "SEARCH_SILO_DB",
    "SEARCH_SILO_BRIEFS_DIR",
    "VERTEX_PROJECT",
]


class Base(unittest.TestCase):
    def setUp(self):
        self.saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}
        self.hooks = (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
            page_audit._OPENER,
            page_audit.time,
            site_audit.SLEEP,
            kv.SLEEP,
            kv.DATAFORSEO_MAX_KEYWORDS,
            competitors.SLEEP,
            gsc_mod.google_access_token,
            bing_mod.TOKEN_SOURCE,
            auth.TOKEN_SOURCES,
        )
        http.SLEEP = lambda s: None
        site_audit.SLEEP = lambda s: None
        kv.SLEEP = lambda s: None
        competitors.SLEEP = lambda s: None
        gsc_mod.google_access_token = lambda scopes: "test-token"
        bing_mod.TOKEN_SOURCE = None
        auth.TOKEN_SOURCES = []
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()
        self.tmp = tempfile.mkdtemp()
        self.calls: list[tuple[str, str]] = []

    def tearDown(self):
        (
            http.TRANSPORT,
            http.SLEEP,
            page_audit.FETCH,
            page_audit.RESOLVE,
            page_audit.allowed_by_robots,
            page_audit._default_fetch,
            page_audit._OPENER,
            page_audit.time,
            site_audit.SLEEP,
            kv.SLEEP,
            kv.DATAFORSEO_MAX_KEYWORDS,
            competitors.SLEEP,
            gsc_mod.google_access_token,
            bing_mod.TOKEN_SOURCE,
            auth.TOKEN_SOURCES,
        ) = self.hooks
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def store(self, name: str = "silo.db") -> Store:
        st = Store(os.path.join(self.tmp, name))
        self.addCleanup(st.close)
        return st


class TestT1UrlSafetyAndApi(Base):
    def test_additional_unsafe_schemes_multicast_and_unresolvable_rejected(self):
        for url in [
            "javascript:alert(1)",
            "data:text/html,<script>",
            "http:///no-host",
            "https://",
        ]:
            with self.assertRaises(page_audit.UnsafeUrl, msg=url):
                page_audit.validate_public_url(url)

        for addr in ["224.0.0.1", "240.0.0.1", "ff02::1", "::"]:
            page_audit.RESOLVE = lambda host, port, a=addr: [a]
            with self.assertRaises(page_audit.UnsafeUrl, msg=addr):
                page_audit.validate_public_url("https://looks-public.example/")

        def fail_resolve(host, port):
            raise OSError("Name or service not known")

        page_audit.RESOLVE = fail_resolve
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit.validate_public_url("https://nonexistent.example/")

    def test_api_audit_and_ai_ready_block_unsafe_urls(self):
        try:
            import httpx  # noqa: F401 - required by fastapi.testclient.TestClient
            from fastapi.testclient import TestClient
        except ImportError as exc:
            if (getattr(exc, "name", "") or "").split(".")[0] not in ("fastapi", "httpx", "starlette"):
                raise
            self.skipTest(f"fastapi/httpx not installed: {exc}")
        from search_silo import api as api_module

        os.environ["SEARCH_SILO_DB"] = os.path.join(self.tmp, "api.db")
        os.environ["SEARCH_SILO_API_TOKEN"] = "tok-t1"
        headers = {"Authorization": "Bearer tok-t1"}
        page_audit.RESOLVE = lambda host, port: ["169.254.169.254"]
        client = TestClient(api_module.app)

        r_file = client.get("/audit", params={"url": "file:///etc/passwd"}, headers=headers)
        self.assertEqual(r_file.status_code, 200)
        self.assertEqual(r_file.json()["status"], "blocked_unsafe_url")

        r_meta = client.get("/audit", params={"url": "http://metadata.example/latest"}, headers=headers)
        self.assertEqual(r_meta.status_code, 200)
        self.assertEqual(r_meta.json()["status"], "blocked_unsafe_url")

        r_ready = client.get("/ai/ready", params={"url": "http://metadata.example/latest"}, headers=headers)
        self.assertEqual(r_ready.status_code, 200)
        self.assertEqual(r_ready.json()["status"], "blocked_unsafe_url")
        self.assertEqual(r_ready.json()["checks"], [])


class TestT2CrossHostRedirectAuthStripping(Base):
    def test_request_json_never_follows_redirect_or_forwards_credentials(self):
        received: list[tuple[str, dict[str, str]]] = []

        class RedirectHandler(http_server.BaseHTTPRequestHandler):
            def do_GET(self):
                received.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
                if self.path.startswith("/redirect"):
                    port = self.server.server_address[1]
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{port}/secret-target")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"leaked": true}')

            def log_message(self, format, *args):
                return

        srv = http_server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]

        http.TRANSPORT = http._urllib_transport
        with self.assertRaises(ProviderError) as ctx:
            http.request_json(
                "test_prov",
                "GET",
                f"http://127.0.0.1:{port}/redirect",
                params={"api_key": "QUERY_SECRET"},
                headers={"Authorization": "Bearer HEADER_SECRET", "X-API-KEY": "XKEY_SECRET"},
                retries=0,
            )
        self.assertEqual(ctx.exception.status, 302)
        self.assertEqual(len(received), 1)
        self.assertTrue(received[0][0].startswith("/redirect"))

    def test_checked_redirect_blocks_private_hop_and_allows_public_hop(self):
        page_audit.RESOLVE = lambda host, port: ["10.0.0.1"] if host == "internal.example" else ["93.184.216.34"]
        req = urllib.request.Request("https://public.example/a")
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit._CheckedRedirect().redirect_request(
                req, None, 302, "Found", {}, "http://internal.example/admin"
            )
        redirected = page_audit._CheckedRedirect().redirect_request(
            req, None, 302, "Found", {}, "https://other-public.example/b"
        )
        self.assertIsNotNone(redirected)
        self.assertEqual(redirected.get_full_url(), "https://other-public.example/b")


class TestT3RobotsTimeoutAndCacheExpiry(Base):
    def test_robots_passes_timeout_and_blocks_on_timeout_error(self):
        seen_timeouts: list[float] = []

        def timed_out(url: str, timeout: float = 20.0):
            seen_timeouts.append(timeout)
            raise TimeoutError("robots read timed out")

        page_audit._default_fetch = timed_out
        self.assertFalse(page_audit.allowed_by_robots("https://slow.example/page"))
        self.assertEqual(seen_timeouts, [10.0])

    def test_robots_cache_expires_after_ttl(self):
        now = [1_000_000.0]
        page_audit.time = types.SimpleNamespace(time=lambda: now[0])
        fetch_calls: list[str] = []

        def fake_robots(url: str, timeout: float = 20.0):
            fetch_calls.append(url)
            if len(fetch_calls) == 1:
                return 200, "User-agent: *\nAllow: /\n", url
            return 200, "User-agent: *\nDisallow: /\n", url

        page_audit._default_fetch = fake_robots
        self.assertTrue(page_audit.allowed_by_robots("https://cache.example/a"))
        self.assertEqual(len(fetch_calls), 1)

        now[0] += page_audit.ROBOTS_TTL_S - 1
        self.assertTrue(page_audit.allowed_by_robots("https://cache.example/b"))
        self.assertEqual(len(fetch_calls), 1)

        now[0] += 2
        self.assertFalse(page_audit.allowed_by_robots("https://cache.example/c"))
        self.assertEqual(len(fetch_calls), 2)

    def test_robots_unsafe_url_is_reraised_not_swallowed(self):
        page_audit.RESOLVE = lambda host, port: ["127.0.0.1"]
        with self.assertRaises(page_audit.UnsafeUrl):
            page_audit.allowed_by_robots("http://private.example/page")


class TestT4OffHostSitemaps(Base):
    def test_off_host_subdomain_and_non_http_sitemaps_never_fetched(self):
        fetched: list[str] = []

        def fetch(url: str):
            fetched.append(url)
            if url == "https://example.com/robots.txt":
                return (
                    200,
                    "Sitemap: file:///etc/passwd\n"
                    "Sitemap: https://cdn.example.com/sm.xml\n"
                    "Sitemap: https://www.example.com/index.xml\n",
                    url,
                )
            if url == "https://www.example.com/index.xml":
                return (
                    200,
                    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<sitemap><loc>ftp://example.com/a.xml</loc></sitemap>"
                    "<sitemap><loc>https://sub.example.com/b.xml</loc></sitemap>"
                    "<sitemap><loc>https://example.com/ok.xml</loc></sitemap>"
                    "</sitemapindex>",
                    url,
                )
            if url == "https://example.com/ok.xml":
                return 200, '<urlset><url><loc>https://example.com/p1</loc></url></urlset>', url
            return 404, "", url

        page_audit.FETCH = fetch
        out = site_audit.discover_urls("example.com")
        self.assertEqual(out["urls"], ["https://example.com/p1"])
        self.assertEqual(
            fetched,
            [
                "https://example.com/robots.txt",
                "https://www.example.com/index.xml",
                "https://example.com/ok.xml",
            ],
        )
        self.assertTrue(any("cdn.example.com/sm.xml" in e and "another host" in e for e in out["errors"]))
        self.assertTrue(any("sub.example.com/b.xml" in e and "another host" in e for e in out["errors"]))

    def test_only_off_host_robots_sitemap_returns_no_urls_and_skips_fetch(self):
        fetched: list[str] = []

        def fetch(url: str):
            fetched.append(url)
            if url.endswith("/robots.txt"):
                return 200, "Sitemap: https://evil.example/s.xml\n", url
            return 200, '<urlset><url><loc>https://example.com/p1</loc></url></urlset>', url

        page_audit.FETCH = fetch
        out = site_audit.discover_urls("example.com")
        self.assertEqual(out["urls"], [])
        self.assertEqual(fetched, ["https://example.com/robots.txt"])
        self.assertTrue(any("another host" in e for e in out["errors"]))


class TestT5TwoSearchConsoleWindows(Base):
    def test_overlapping_gsc_ai_windows_are_not_summed_in_brief(self):
        st = self.store()
        st.save_serp(
            SerpResponse("google", "serper", "kw", items=[SerpItem(1, "Own", "https://example.com/p")]),
            "gb",
        )
        st.save_owned(
            "sc-domain:example.com",
            "gsc_ai",
            [MetricRow({"query": "kw", "page": "https://example.com/p"}, 15, 200, 0.075, 4.0)],
            "2026-09-01",
            "2026-11-29",
        )
        st.save_owned(
            "sc-domain:example.com",
            "gsc_ai",
            [MetricRow({"query": "kw", "page": "https://example.com/p"}, 22, 250, 0.088, 3.0)],
            "2026-09-02",
            "2026-11-30",
        )
        brief = export_brief.keyword_brief(st, "kw", "example.com")
        self.assertEqual(brief["own"]["ai_feature_clicks"], 22.0)

    def test_overlapping_gsc_windows_multiple_pages_use_latest_window_in_brief_and_html(self):
        st = self.store()
        st.save_owned(
            "sc-domain:example.com",
            "gsc",
            [
                MetricRow({"query": "kw", "page": "https://example.com/a"}, 40, 400, 0.1, 2.0),
                MetricRow({"query": "kw", "page": "https://example.com/b"}, 60, 600, 0.1, 4.0),
            ],
            "2026-09-01",
            "2026-11-29",
        )
        st.save_owned(
            "sc-domain:example.com",
            "gsc",
            [
                MetricRow({"query": "kw", "page": "https://example.com/a"}, 30, 500, 0.06, 1.0),
                MetricRow({"query": "kw", "page": "https://example.com/b"}, 50, 500, 0.10, 3.0),
            ],
            "2026-09-02",
            "2026-11-30",
        )
        brief = export_brief.keyword_brief(st, "kw", "example.com")
        self.assertEqual(brief["own"]["search_console"], {"clicks": 80.0, "impressions": 1000.0, "avg_position": 2.0})
        html_out = report_html.build_report(st, "example.com")
        self.assertIn("80 clicks and 1,000 impressions", html_out)
        self.assertNotIn("100 clicks", html_out)


class TestT6TokenOnlyEmptyAiOverview(Base):
    def test_token_only_in_related_questions_with_error_followup_is_not_present(self):
        os.environ["SERPAPI_KEY"] = "k"

        def transport(method, url, headers, body, timeout):
            self.calls.append((method, url))
            if "google_ai_overview" in url:
                return 200, json.dumps({"ai_overview": {"error": "Can't generate right now"}}).encode()
            return 200, json.dumps({
                "related_questions": [{"type": "ai_overview", "page_token": "tok2"}],
                "organic_results": [],
            }).encode()

        http.TRANSPORT = transport
        feat = SerpApiFeatures().features("kw", own_domain="example.com")
        self.assertFalse(feat["ai_overview"]["present"])
        self.assertFalse(feat["present"]["ai_overview"])
        self.assertTrue(feat["ai_overview"]["needed_second_request"])
        self.assertEqual(feat["ai_overview"]["cited_urls"], [])
        self.assertEqual(len(self.calls), 2)

    def test_token_only_empty_followup_stored_and_counted_as_absent(self):
        os.environ["SERPAPI_KEY"] = "k"

        def transport(method, url, headers, body, timeout):
            if "google_ai_overview" in url:
                return 200, b"{}"
            return 200, json.dumps({"ai_overview": {"page_token": "tok"}, "organic_results": []}).encode()

        http.TRANSPORT = transport
        st = self.store()
        out = competitors.fetch_serp_features(st, Registry(), ["kw"], "example.com")
        self.assertEqual(out["checked"], 1)
        self.assertEqual(out["with_ai_overview"], 0)
        row = st.query("SELECT ai_overview_present, own_cited_in_ai_overview FROM serp_features")[0]
        self.assertEqual(row["ai_overview_present"], 0)
        trend = trends.ai_overview_trend(st)
        self.assertEqual(trend[0]["with_ai_overview"], 0)


class TestT7DataForSeoBatchFailureAndPacing(Base):
    def test_429_retry_pacing_and_partial_persistence_via_fetch_volumes(self):
        os.environ["DATAFORSEO_LOGIN"] = "login"
        os.environ["DATAFORSEO_PASSWORD"] = "pw"
        kv.DATAFORSEO_MAX_KEYWORDS = 2

        http_sleeps: list[float] = []
        kv_sleeps: list[float] = []
        http.SLEEP = http_sleeps.append
        kv.SLEEP = kv_sleeps.append

        def transport(method, url, headers, body, timeout):
            kws = json.loads(body)[0]["keywords"]
            if "k2" in kws:
                return 429, json.dumps({"status_message": "rate limit"}).encode()
            vols = {"k0": 100, "k1": 200, "k4": 500}
            return 200, json.dumps({
                "status_code": 20000,
                "tasks": [{
                    "status_code": 20000,
                    "result": [{"keyword": k, "search_volume": vols[k], "competition": "LOW", "cpc": 1.0} for k in kws],
                }],
            }).encode()

        http.TRANSPORT = transport
        st = self.store()
        out = competitors.fetch_volumes(st, Registry(), ["k0", "k1", "k2", "k3", "k4"], country="gb")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["requested"], 5)
        self.assertEqual(out["returned"], 3)
        self.assertEqual(http_sleeps, [1.5, 3.0])
        self.assertEqual(kv_sleeps, [5.0, 5.0])
        saved = st.query("SELECT keyword, avg_monthly_searches FROM keyword_volumes ORDER BY keyword")
        self.assertEqual(
            saved,
            [
                {"keyword": "k0", "avg_monthly_searches": 100},
                {"keyword": "k1", "avg_monthly_searches": 200},
                {"keyword": "k4", "avg_monthly_searches": 500},
            ],
        )


class TestT8PerplexityNullContent(Base):
    def test_perplexity_null_content_does_not_abort_citation_check(self):
        os.environ["PERPLEXITY_API_KEY"] = "pplx-test"

        def transport(method, url, headers, body, timeout):
            q = json.loads(body)["messages"][0]["content"]
            if q == "q1":
                return 200, json.dumps({
                    "choices": [{"message": {"content": None}}],
                    "citations": ["https://site.example/a"],
                }).encode()
            return 200, json.dumps({
                "choices": [{"message": {"content": "hello"}}],
                "citations": ["https://rival.example/b"],
            }).encode()

        http.TRANSPORT = transport
        st = self.store()
        res = ai_visibility.citation_check(st, Registry(), ["q1", "q2"], "site.example")
        self.assertEqual(
            res["engines"]["perplexity"],
            {"queries_answered": 2, "errors": 0, "own_cited_in": 1, "own_citation_share": 0.5},
        )
        rows = st.query("SELECT query, status, answer FROM ai_answers ORDER BY id")
        self.assertEqual(rows[0], {"query": "q1", "status": "ok", "answer": ""})
        self.assertEqual(rows[1], {"query": "q2", "status": "ok", "answer": "hello"})

    def test_perplexity_null_message_object_returns_empty_answer(self):
        os.environ["PERPLEXITY_API_KEY"] = "pplx-test"
        http.TRANSPORT = lambda m, u, h, b, t: (200, json.dumps({"choices": [{"message": None}], "citations": []}).encode())
        self.assertEqual(PerplexitySonar().ask("q"), {"answer": "", "citations": []})


class TestT9CountryMixingAndExactGscSiteMatch(Base):
    def test_exact_gsc_site_match_in_report_html_and_export_brief(self):
        st = self.store()
        st.save_owned(
            "sc-domain:myexample.com",
            "gsc",
            [MetricRow({"query": "secret-query", "page": "https://myexample.com/"}, 777, 8888, 0.08, 1.5)],
            "2026-11-01",
            "2026-11-30",
        )
        st.save_owned(
            "sc-domain:myexample.com",
            "gsc_ai",
            [MetricRow({"query": "secret-query", "page": "https://myexample.com/"}, 55, 666, 0.08, 1.5)],
            "2026-11-01",
            "2026-11-30",
        )
        html_out = report_html.build_report(st, "example.com")
        self.assertNotIn("777", html_out)
        self.assertNotIn("secret-query", html_out)
        self.assertIn("No Search Console data yet", html_out)

        brief = export_brief.keyword_brief(st, "secret-query", "example.com")
        self.assertIsNone(brief["own"]["search_console"])
        self.assertIsNone(brief["own"]["ai_feature_clicks"])

    def test_trends_rank_changes_does_not_mix_countries(self):
        st = self.store()
        st.save_serp(
            SerpResponse("google", "serper", "loft cost", items=[SerpItem(5, "t", "https://red.example/a")]),
            "gb",
        )
        st.save_serp(
            SerpResponse("google", "serper", "loft cost", items=[SerpItem(2, "t", "https://red.example/a")]),
            "gb",
        )
        st.save_serp(
            SerpResponse("google", "serper", "loft cost", items=[SerpItem(9, "t", "https://red.example/a")]),
            "us",
        )
        rows = {(r["country"], r["engine"]): r for r in trends.rank_changes(st, "red.example")["rows"]}
        self.assertEqual((rows[("gb", "google")]["status"], rows[("gb", "google")]["change"]), ("up", 3))
        self.assertEqual(rows[("us", "google")]["status"], "no_previous_snapshot")
        self.assertEqual(rows[("us", "google")]["current_position"], 9)


class TestT10RedactionInStoredErrorText(Base):
    def test_stored_error_text_in_db_and_jobs_omits_keys(self):
        st = self.store()

        os.environ["OPENAI_API_KEY"] = "sk-proj-SECRETKEY999999"
        http.TRANSPORT = lambda m, u, h, b, t: (
            401,
            json.dumps({"error": {"message": "Invalid API key: sk-proj-SECRETKEY999999"}}).encode(),
        )
        ai_visibility.citation_check(st, Registry(), ["q1"], "example.com")
        ai_row = st.query("SELECT status, answer FROM ai_answers")[0]
        self.assertEqual(ai_row["status"], "error")
        self.assertNotIn("SECRETKEY999999", ai_row["answer"])
        self.assertIn("sk-***", ai_row["answer"])
        os.environ.pop("OPENAI_API_KEY", None)

        os.environ["SERPAPI_KEY"] = "SERPAPISECRET999"

        def bad_url(method, url, headers, body, timeout):
            raise ValueError(f"bad url {url}")

        http.TRANSPORT = bad_url
        competitors.research(st, Registry(), ["kw"], "example.com", ["bing"], audit=False)
        snap = st.query("SELECT status, detail FROM serp_snapshots")[0]
        self.assertEqual(snap["status"], "error")
        self.assertNotIn("SERPAPISECRET999", snap["detail"])
        os.environ.pop("SERPAPI_KEY", None)

        os.environ["BING_WEBMASTER_API_KEY"] = "BINGSECRET999"
        http.TRANSPORT = lambda m, u, h, b, t: (401, b"Invalid apikey=BINGSECRET999")
        out = jobs.run_site(
            {"domain": "example.com", "bing_site": "https://example.com/", "steps": ["import_bing"]},
            st,
            Registry(),
            os.path.join(self.tmp, "briefs"),
        )
        step = out["steps"]["import_bing"]
        self.assertEqual(step["status"], "error")
        self.assertNotIn("BINGSECRET999", step["detail"])


class TestT11XRobotsTagNoindex(Base):
    def test_default_fetch_captures_x_robots_tag_and_audit_url_surfaces_noindex(self):
        class _FakeHeaders:
            def __init__(self, mapping: dict[str, str]):
                self._m = {k.lower(): v for k, v in mapping.items()}

            def get_content_charset(self):
                return "utf-8"

            def get(self, key: str, default=None):
                return self._m.get(key.lower(), default)

        class _FakeResp:
            def __init__(self, status: int, body: bytes, final_url: str, headers: dict[str, str]):
                self.status = status
                self._body = body
                self._final = final_url
                self.headers = _FakeHeaders(headers)

            def read(self, n: int = -1):
                return self._body[:n] if n >= 0 else self._body

            def geturl(self):
                return self._final

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _FakeOpener:
            def open(self, req, timeout=20.0):
                return _FakeResp(
                    200,
                    b"<html><head><title>Hi</title></head><body><h1>Hi</h1><p>some text</p></body></html>",
                    req.full_url,
                    {"X-Robots-Tag": "noindex, nosnippet"},
                )

        page_audit.RESOLVE = lambda host, port: ["93.184.216.34"]
        page_audit.allowed_by_robots = lambda url: True
        page_audit._OPENER = _FakeOpener()
        page_audit.FETCH = page_audit._default_fetch

        audit = page_audit.audit_url("https://example.com/page")
        self.assertEqual(audit["status"], "ok")
        self.assertEqual(audit["x_robots_tag"], "noindex, nosnippet")
        self.assertIn("noindex", audit["robots_meta"].lower())

    def test_site_audit_summarise_counts_x_robots_tag_noindex_combined_with_meta(self):
        page_audit.allowed_by_robots = lambda url: True

        def fetch(url: str):
            page_audit.X_ROBOTS[url] = "NOINDEX"
            return (
                200,
                '<html><head><title>T</title><meta name="robots" content="nofollow"></head>'
                "<body><h1>T</h1><p>" + "word " * 320 + "</p></body></html>",
                url,
            )

        page_audit.FETCH = fetch
        audit = page_audit.audit_url("https://example.com/p")
        self.assertEqual(audit["robots_meta"], "nofollow, NOINDEX")
        summary = site_audit.summarise([audit])
        self.assertEqual(summary["issues"]["noindex"], {"count": 1, "examples": ["https://example.com/p"]})


if __name__ == "__main__":
    unittest.main()
